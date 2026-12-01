"""FastAPI application for the AXIS A6 control console."""
from __future__ import annotations

import asyncio
import os
import platform
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import WEB_DIST, settings, programs
from .kinematics import GEOMETRY, JOINT_LABELS, JOINT_LIMITS, JOINT_NAMES
from .robot import RobotController, RobotError
from .sorting import SortingService
from .auto_pick import AutoPickError, AutoPickService
from .free_motion import FreeMotionService


controller = RobotController(settings, programs)
sorting = SortingService(controller)
auto_pick = AutoPickService(controller)
free_motion = FreeMotionService(controller)


def _link_watchdog() -> None:
    """Re-open the serial link automatically after a drop."""
    last_port = {"value": None}
    while True:
        try:
            state = controller.state() or {}
            conn = state.get("connection") or {}
            port = (conn.get("port") or "").strip()
            if conn.get("open") and port:
                last_port["value"] = port
            elif last_port["value"] and not conn.get("open"):
                available = []
                try:
                    from serial.tools import list_ports
                    available = [p.device for p in list_ports.comports()]
                except Exception:
                    available = []
                if not available or last_port["value"] in available:
                    try:
                        controller.connect(last_port["value"], 115200, "micropython")
                    except Exception:
                        pass
        except Exception:
            pass
        time.sleep(3.0)


threading.Thread(target=_link_watchdog, name="link-watchdog", daemon=True).start()


class ConnectBody(BaseModel):
    port: str
    baudrate: int = Field(default=115200, ge=1200, le=3000000)
    protocol: str = "monitor"
    mirrorPort: str | None = None
    mirrorPorts: list[str] | None = None


class JointsBody(BaseModel):
    joints: list[float]
    speed: float | None = Field(default=None, ge=5, le=100)


class JogJointBody(BaseModel):
    joint: int = Field(ge=1, le=6)
    delta: float = Field(ge=-30, le=30)


class CartesianBody(BaseModel):
    x: float
    y: float
    z: float
    rx: float = 0
    ry: float = 0
    rz: float = 0
    speed: float | None = Field(default=None, ge=5, le=100)


class JogCartesianBody(BaseModel):
    axis: str
    delta: float = Field(ge=-30, le=30)


class SpeedBody(BaseModel):
    speed: float = Field(ge=5, le=100)


class GripperBody(BaseModel):
    action: str = "set"
    value: float | None = Field(default=None, ge=0, le=100)


class ServoBody(BaseModel):
    channel: int = Field(ge=1, le=6)
    pulse: int = Field(ge=500, le=2500)
    timeMs: int = Field(default=600, ge=100, le=5000)


class ServoItemBody(BaseModel):
    channel: int = Field(ge=1, le=6)
    pulse: int = Field(ge=500, le=2500)


class ServosBody(BaseModel):
    servos: list[ServoItemBody] = Field(min_length=1, max_length=8)
    timeMs: int = Field(default=220, ge=80, le=2000)


class ConsoleBody(BaseModel):
    command: str = Field(min_length=1, max_length=1000)


class AutoPickBody(BaseModel):
    color: str = Field(default="red")
    # flip: grasp the block, turn it over once, then place it.
    flip: bool = Field(default=False)


class MarkNudgeBody(BaseModel):
    channel: int = Field(ge=1, le=5)
    delta: int = Field(ge=-100, le=100)


class ProgramStepBody(BaseModel):
    id: str | None = None
    name: str | None = None
    joints: list[float]
    speed: float = 30
    dwell: float = 0.3
    enabled: bool = True


class ProgramBody(BaseModel):
    name: str
    description: str = ""
    id: str | None = None
    steps: list[ProgramStepBody]


@asynccontextmanager
async def lifespan(app: FastAPI):
    controller.start()
    if not os.environ.get("AXIS_NO_AUTO_CONNECT"):
        threading.Thread(target=controller.auto_connect, name="auto-connect", daemon=True).start()
    yield
    auto_pick.stop()
    free_motion.stop()
    sorting.shutdown()
    controller.shutdown()


app = FastAPI(title="AXIS A6 Control Service", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RobotError)
async def robot_error_handler(request, exc: RobotError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "extra": exc.detail},
    )


@app.get("/api/health")
def health():
    return {"ok": True, "service": "axis-a6", "version": "0.1.0"}


@app.get("/api/bootstrap")
def bootstrap():
    payload = controller.bootstrap()
    payload["system"] = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "jointNames": list(JOINT_NAMES),
        "jointLabels": list(JOINT_LABELS),
        "jointLimits": [list(v) for v in JOINT_LIMITS],
        "geometry": GEOMETRY.as_dict(),
        "appVersion": "0.1.0",
    }
    return payload


@app.get("/api/state")
def state():
    return controller.state()


@app.get("/api/ports")
def ports():
    return {"ports": controller.ports()}


@app.get("/api/logs")
def logs(after: int = Query(default=0, ge=0), limit: int = Query(default=200, ge=1, le=500)):
    return {"logs": controller.logs_since(after, limit)}


@app.websocket("/ws")
async def websocket_state(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(controller.state())
            await asyncio.sleep(0.05)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        pass


@app.post("/api/device/reconnect")
def device_reconnect():
    """Re-open the serial link on the port we were last using."""
    state = controller.state() or {}
    port = ((state.get("connection") or {}).get("port") or "").strip()
    if not port:
        return JSONResponse({"detail": "没有上次连接的端口，请手动连接"}, status_code=409)
    try:
        controller.disconnect()
    except Exception:
        pass
    time.sleep(0.5)
    return controller.connect(port, 115200, "micropython")


@app.post("/api/camera/restart")
def camera_restart(body: dict):
    """Kill and relaunch the OpenMV MJPEG stream process."""
    import subprocess
    http_port = str(body.get("httpPort", "8101"))
    com_port = str(body.get("comPort", "COM19"))
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*http-port " + http_port + "*' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=25)
    except Exception:
        pass
    time.sleep(1.5)
    try:
        subprocess.Popen(
            [sys.executable, "-u", "scripts/openmv_usb_mjpeg.py",
             "--port", com_port, "--http-port", http_port],
            cwd=str(Path(__file__).resolve().parents[1]),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        return JSONResponse({"detail": f"启动失败：{exc}"}, status_code=500)
    time.sleep(3.0)
    return {"ok": True, "httpPort": http_port, "comPort": com_port}


@app.post("/api/device/connect")
def connect(body: ConnectBody):
    return controller.connect(
        body.port.strip(),
        body.baudrate,
        body.protocol,
        body.mirrorPort.strip() if body.mirrorPort else None,
        [value.strip() for value in body.mirrorPorts or [] if value.strip()],
    )


@app.post("/api/device/disconnect")
def disconnect():
    return controller.disconnect()


@app.post("/api/device/auto-connect")
def auto_connect():
    return controller.auto_connect()


@app.post("/api/device/restore-firmware")
def restore_firmware():
    return controller.restore_firmware()


@app.post("/api/drive/enable")
def enable_drive():
    return controller.enable_servo()


@app.post("/api/drive/disable")
def disable_drive():
    return controller.disable_servo()


@app.post("/api/safety/estop")
def estop():
    return controller.emergency_stop()


@app.post("/api/safety/estop/reset")
def reset_estop():
    return controller.clear_emergency_stop()


@app.post("/api/motion/joints")
def motion_joints(body: JointsBody):
    return controller.move_joints(body.joints, body.speed)


@app.post("/api/motion/jog-joint")
def motion_jog_joint(body: JogJointBody):
    return controller.jog_joint(body.joint, body.delta)


@app.post("/api/motion/cartesian")
def motion_cartesian(body: CartesianBody):
    return controller.move_cartesian(body.model_dump(), body.speed)


@app.post("/api/motion/jog-cartesian")
def motion_jog_cartesian(body: JogCartesianBody):
    return controller.jog_cartesian(body.axis, body.delta)


@app.post("/api/motion/preset/{name}")
def motion_preset(name: str):
    return controller.go_to_preset(name)


@app.post("/api/motion/stop")
def motion_stop():
    return controller.stop_motion()


@app.post("/api/motion/speed")
def motion_speed(body: SpeedBody):
    return controller.set_speed(body.speed)


@app.post("/api/gripper")
def gripper(body: GripperBody):
    return controller.set_gripper(body.action, body.value)


@app.post("/api/servo")
def servo(body: ServoBody):
    return controller.set_bus_servo(body.channel, body.pulse, body.timeMs)


@app.post("/api/servos")
def servos(body: ServosBody):
    # Any motion request implies "the servos should be powered".  Without this
    # the 复位 button failed with 409 whenever the output had been disabled.
    try:
        state = controller.state() or {}
        if not (state.get("safety") or {}).get("physicalOutput"):
            controller.enable_servo()
    except Exception:
        pass
    return controller.set_bus_servos(
        [item.model_dump() for item in body.servos], body.timeMs
    )


@app.post("/api/servo/stop")
def stop_servos():
    return controller.stop_bus_servos()


@app.post("/api/console")
def console(body: ConsoleBody):
    return controller.send_raw(body.command)


@app.get("/api/programs")
def list_programs():
    return {"programs": controller.programs.list()}


@app.post("/api/programs")
def create_program(body: ProgramBody):
    return controller.create_program(body.model_dump())


@app.put("/api/programs/{program_id}")
def update_program(program_id: str, body: ProgramBody):
    payload = body.model_dump()
    payload["id"] = program_id
    return controller.update_program(program_id, payload)


@app.delete("/api/programs/{program_id}")
def delete_program(program_id: str):
    return controller.delete_program(program_id)


@app.post("/api/programs/{program_id}/run")
def run_program(program_id: str):
    return controller.start_program(program_id)


@app.post("/api/programs/pause")
def pause_program():
    return controller.pause_program()


@app.post("/api/programs/resume")
def resume_program():
    return controller.resume_program()


@app.post("/api/programs/stop")
def stop_program():
    return controller.stop_program()


@app.get("/api/free/status")
def free_status():
    return free_motion.status()


@app.post("/api/free/start")
def free_start():
    return free_motion.start()


@app.post("/api/free/stop")
def free_stop():
    return free_motion.stop()


@app.get("/mark", response_class=HTMLResponse)
def mark_page():
    return """<!doctype html><html><head><meta charset='utf-8'><title>AXIS 固定抓取位置</title>
<style>body{background:#141610;color:#e8e4d8;font-family:system-ui;padding:24px}button{font-size:22px;padding:16px 28px;margin:10px;border-radius:10px;border:1px solid #4c8f68;background:#262922;color:#8fe0b3;cursor:pointer}button.red{border-color:#d35b48;color:#ff9a88}pre{white-space:pre-wrap;background:#1d2019;padding:16px;border-radius:8px}</style></head>
<body><h1>固定抓取位置</h1><p>1. 手动把夹爪移到方块位置。 2. 点“标记位置”。 3. 移开。 4. 点“抓取标记位”。</p>
<button onclick='mark()'>标记位置</button><button class='red' onclick='grab()'>抓取标记位</button><div style='margin-top:14px'>
<button onclick='nudge(1,5)'>底座左 +5</button><button onclick='nudge(1,-5)'>底座右 -5</button>
<button onclick='nudge(2,5)'>大臂 +5</button><button onclick='nudge(2,-5)'>大臂 -5</button>
<button onclick='nudge(3,5)'>小臂 +5</button><button onclick='nudge(3,-5)'>小臂 -5</button>
<button onclick='nudge(4,5)'>腕 +5</button><button onclick='nudge(4,-5)'>腕 -5</button>
<button onclick='nudge(1,10)'>底座左 +10</button><button onclick='nudge(1,-10)'>底座右 -10</button>
<button onclick='nudge(2,10)'>大臂 +10</button><button onclick='nudge(2,-10)'>大臂 -10</button>
<button onclick='nudge(4,10)'>腕 +10</button><button onclick='nudge(4,-10)'>腕 -10</button>
</div><pre id='out'>ready</pre>
<script>
async function post(url, body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});const t=await r.text();document.getElementById('out').textContent=t;return t}
async function mark(){await post('/api/auto/mark',{color:'auto'})}
async function grab(){await post('/api/auto/mark-pick')}
async function nudge(ch,delta){await post('/api/auto/mark-nudge',{channel:ch,delta:delta})}
</script></body></html>"""


@app.get("/api/auto/status")
def auto_status():
    return auto_pick.status()


@app.post("/api/auto/start")
def auto_start(body: AutoPickBody):
    # Make 开始抓取 self-sufficient: if the servo output is off (the usual
    # cause of "自动抓取异常：物理输出未使能"), turn it on first instead of
    # failing the whole run.
    try:
        if not getattr(controller, "drive_enabled", False):
            controller.enable_servo()
    except Exception:
        pass
    return auto_pick.start(body.color, flip=body.flip)


@app.post("/api/auto/stop")
def auto_stop():
    return auto_pick.stop()


@app.post("/api/auto/mark")
def auto_mark(body: AutoPickBody):
    return auto_pick.mark(body.color)


@app.post("/api/auto/mark-nudge")
def auto_mark_nudge(body: MarkNudgeBody):
    return auto_pick.mark_nudge(body.channel, body.delta)


@app.post("/api/auto/mark-pick")
def auto_mark_pick():
    try:
        return auto_pick.mark_pick()
    except AutoPickError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=409)


@app.post("/api/auto/place-teach")
def auto_place_teach(body: AutoPickBody):
    try:
        return auto_pick.teach_place(body.color)
    except AutoPickError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=409)


class BackoffBody(BaseModel):
    delta: int = 0
    us: int | None = None


@app.get("/api/auto/learn")
def auto_learned():
    return auto_pick.learned()


@app.post("/api/auto/learn/reset")
def auto_learn_reset():
    return auto_pick.reset_learning()


@app.post("/api/auto/remember-jaw")
def auto_remember_jaw(body: AutoPickBody):
    try:
        return auto_pick.remember_jaw(body.color)
    except AutoPickError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/api/auto/backoff")
def auto_backoff():
    return {"us": auto_pick.backoff()}


@app.post("/api/auto/backoff")
def auto_backoff_set(body: BackoffBody):
    return {"us": auto_pick.set_backoff(body.delta, body.us)}


@app.get("/api/detect")
def detect_probe(color: str = "auto"):
    """Live single-shot detection so the dual page keeps a box on screen even
    when no automatic pick is running."""
    try:
        return auto_pick.probe(color)
    except AutoPickError as exc:
        return JSONResponse({"detail": str(exc), "found": False}, status_code=200)


@app.post("/api/auto/calibrate")
def auto_calibrate(body: AutoPickBody):
    try:
        return auto_pick.calibrate(body.color)
    except AutoPickError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/api/sorting/status")
def sorting_status():
    return sorting.status()


@app.post("/api/sorting/start")
def sorting_start():
    return sorting.start()


@app.post("/api/sorting/pause")
def sorting_pause():
    return sorting.pause()


@app.post("/api/sorting/resume")
def sorting_resume():
    return sorting.resume()


@app.post("/api/sorting/reset")
def sorting_reset():
    return sorting.reset()


@app.post("/api/sorting/analyze")
def sorting_analyze():
    return sorting.analyze()


# ---------------------------------------------------------------- static web app
if WEB_DIST.exists():
    assets = WEB_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/")
    def index():
        return FileResponse(WEB_DIST / "index.html")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "未找到接口"}, status_code=404)
        candidate = (WEB_DIST / full_path).resolve()
        try:
            candidate.relative_to(WEB_DIST.resolve())
        except ValueError:
            return JSONResponse({"detail": "未找到资源"}, status_code=404)
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(WEB_DIST / "index.html")
else:
    @app.get("/")
    def no_frontend():
        return {
            "service": "AXIS A6",
            "message": "前端尚未构建。在 web/ 运行 npm install && npm run build，或使用 npm run dev。",
        }


def run():
    host = os.environ.get("AXIS_HOST", "127.0.0.1")
    port = int(os.environ.get("AXIS_PORT", "8765"))
    uvicorn.run("server.main:app", host=host, port=port, reload=False, log_level="info")


if __name__ == "__main__":
    run()
