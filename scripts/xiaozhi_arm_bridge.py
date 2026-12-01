r"""Bridge XiaoZhi MCP tool calls to the local AXIS A6 arm service.

Run after obtaining the agent's MCP endpoint from the XiaoZhi console:

    $env:XIAOZHI_MCP_URL = "wss://api.xiaozhi.me/mcp/?token=..."
    .\.venv\Scripts\python.exe -u scripts\xiaozhi_arm_bridge.py

The arm service must be running at http://127.0.0.1:8765. The bridge only
calls local HTTP APIs; no arm serial port is opened by this process.
"""
import asyncio
import io
import json
import math
import os
import sys
import time
from pathlib import Path

# The tunnel logs every JSON-RPC frame and the tool descriptions contain "µ" and
# Chinese text.  On a GBK console (plain PowerShell, double-click launch) that
# raises UnicodeEncodeError in the middle of a response and drops the MCP link,
# so pin our own streams to UTF-8 instead of trusting the console code page.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_MUTEX_HANDLE = None


def _claim_single_instance() -> bool:
    """Only one MCP bridge may hold the XiaoZhi endpoint at a time.

    Each bridge process commits ~800 MB.  When the supervisor failed to see an
    existing copy it started a new one every 8 seconds until Windows ran out of
    commit and reset.  The mutex makes duplicates exit before the heavy imports.
    """
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, "Local\\AXIS_A6_XiaoZhiBridge")
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            return False
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


if not _claim_single_instance():
    print("[XIAOZHI] another bridge is already running; exiting", flush=True)
    raise SystemExit(0)

# numpy's bundled OpenBLAS reserves ~790 MB of commit for 24 threads just by
# being imported.  Duplicated bridge processes turned that into an out-of-
# commit reset; one thread is plenty for colour detection.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import httpx
import numpy as np
from PIL import Image
from da2_xiaozhi_tunnel import WebSocketTunnelMCP

ARM_BASE = os.environ.get("AXIS_ARM_BASE", "http://127.0.0.1:8765")
MCP_URL = os.environ.get("XIAOZHI_MCP_URL", "").strip()
if not MCP_URL:
    _url_file = Path(__file__).resolve().parents[1] / ".xiaozhi_mcp_url"
    if _url_file.exists():
        MCP_URL = _url_file.read_text(encoding="utf-8").strip()
POSE_FILE = Path(__file__).resolve().parents[1] / "data" / "xiaozhi_poses.json"
VISION_URL = os.environ.get("AXIS_VISION_URL", "http://127.0.0.1:8101/snapshot")


async def fetch_vision_frame() -> bytes:
    async with httpx.AsyncClient(timeout=6.0) as vision_client:
        response = await vision_client.get(VISION_URL)
        response.raise_for_status()
        return response.content


def detect_color_object(frame: bytes, color: str) -> dict:
    image = Image.open(io.BytesIO(frame)).convert("RGB")
    pixels = np.asarray(image).astype(np.float32)
    red = pixels[:, :, 0]
    green = pixels[:, :, 1]
    blue = pixels[:, :, 2]
    key = str(color).strip().lower()
    if key in {"red", "红", "红色"}:
        mask = ((red > 90) & (red > green * 1.35) & (red > blue * 1.35)) | (
            (red > 55)
            & (blue > 40)
            & (green < red * 0.9)
            & (green < blue * 0.9)
            & (saturation > 0.25)
            & (maximum > 45)
        )
    elif key in {"green", "绿", "绿色"}:
        mask = (green > 75) & (green > red * 1.2) & (green > blue * 1.15)
    elif key in {"blue", "蓝", "蓝色"}:
        mask = (blue > 75) & (blue > red * 1.2) & (blue > green * 1.1)
    elif key in {"yellow", "黄", "黄色"}:
        mask = (red > 110) & (green > 100) & (blue < red * 0.7) & (blue < green * 0.8)
    else:
        raise ValueError("只支持 red/green/blue/yellow")
    maximum = pixels.max(axis=2)
    minimum = pixels.min(axis=2)
    saturation = (maximum - minimum) / np.maximum(maximum, 1.0)
    # Reject washed-out walls, curtains and shadows: a real colored block is
    # saturated and compact, not a huge low-saturation background region.
    mask &= (saturation > 0.42) & (maximum > 65)
    ys, xs = np.nonzero(mask)
    area = int(xs.size)
    if area < 250:
        return {"found": False, "color": key, "area": area}
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    height, width = mask.shape
    box_area = max(1, (x1 - x0 + 1) * (y1 - y0 + 1))
    fill = area / box_area
    if fill < 0.28 or area > width * height * 0.22:
        return {"found": False, "color": key, "area": area, "fill": round(fill, 3)}
    return {
        "found": True,
        "color": key,
        "area": area,
        "fill": round(fill, 3),
        "bbox": [x0, y0, x1, y1],
        "center": [round(float(xs.mean()) / width, 3), round(float(ys.mean()) / height, 3)],
        "size": [width, height],
    }


def load_poses() -> dict:
    try:
        payload = json.loads(POSE_FILE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def save_poses(poses: dict) -> None:
    POSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    POSE_FILE.write_text(json.dumps(poses, ensure_ascii=False, indent=2), encoding="utf-8")


def pose_key(name: str) -> str:
    key = str(name).strip().lower()
    if key in {"抓取位", "抓取", "pick", "grab"}:
        return "pick"
    if key in {"提升位", "提升", "lift"}:
        return "lift"
    if key in {"放置位", "放置", "place", "drop"}:
        return "place"
    if key in {"放置接近位", "接近放置位", "place_approach", "approach"}:
        return "place_approach"
    if key in {"后退位", "后退", "retreat", "放置后退"}:
        return "retreat"
    if key in {"识别位", "识别点", "识别", "inspect", "camera"}:
        return "inspect"
    if key in {"翻面位", "翻面", "翻转位", "翻转", "flip"}:
        return "flip"
    if key in {"赣州格口", "赣州格", "赣州", "bin_ganzhou", "ganzhou"}:
        return "bin_ganzhou"
    if key in {"南昌格口", "南昌格", "南昌", "bin_nanchang", "nanchang"}:
        return "bin_nanchang"
    if key in {"深圳格口", "深圳格", "深圳", "bin_shenzhen", "shenzhen"}:
        return "bin_shenzhen"
    return key or "pick"
DEG_PER_US = 0.135
JOINT_MAP = {
    "1": 1, "底座": 1, "base": 1,
    "2": 2, "大臂": 2, "shoulder": 2,
    "3": 3, "小臂": 3, "elbow": 3,
    "4": 4, "腕俯仰": 4, "腕部俯仰": 4, "wrist_pitch": 4,
    "5": 5, "腕旋转": 5, "腕部旋转": 5, "wrist_roll": 5,
    "6": 6, "夹爪": 6, "gripper": 6,
}

client = httpx.AsyncClient(base_url=ARM_BASE, timeout=8.0)


# Which arm the plain tools (home/move/gripper/grasp/...) act on.  Voice sets
# it with arm_select ("切到二号机"), then every existing command applies to that
# arm -- no need to duplicate every tool per arm.
ACTIVE_ARM = {"id": 1}


def _circle_steps():
    """Smooth circle: 32 tiny steps instead of 4 stiff corners."""
    import math as _m
    steps = []
    for _lap in range(2):
        for i in range(16):
            a = (i / 16.0) * 2 * _m.pi
            steps.append(([{"channel": 1, "pulse": int(round(1500 + 220 * _m.cos(a)))},
                           {"channel": 2, "pulse": int(round(1530 + 150 * _m.sin(a)))}], 110, 120))
    steps.append(([{"channel": 1, "pulse": 1500}, {"channel": 2, "pulse": 1600}], 300, 400))
    return steps


def _shape_steps(vertices, per_edge: int, steps_extra=None):
    """Interpolate a closed polygon into smooth small steps."""
    steps = []
    pts = list(vertices) + [vertices[0]]
    for seg in range(len(vertices)):
        x0, y0 = pts[seg]
        x1, y1 = pts[seg + 1]
        for i in range(per_edge):
            k = i / float(per_edge)
            steps.append(([{"channel": 1, "pulse": int(round(x0 + (x1 - x0) * k))},
                           {"channel": 2, "pulse": int(round(y0 + (y1 - y0) * k))}], 110, 120))
    steps.append(([{"channel": 1, "pulse": 1500}, {"channel": 2, "pulse": 1600}], 300, 400))
    return steps


def _triangle_steps():
    return _shape_steps([(1300, 1660), (1700, 1660), (1500, 1360)], 12)


def _square_steps():
    return _shape_steps([(1340, 1660), (1660, 1660), (1660, 1420), (1340, 1420)], 10)


def _heart_steps():
    """Heart outline from the classic parametric curve, 44 small steps."""
    import math as _m
    steps = []
    n = 64
    for i in range(n + 1):
        t = (i / float(n)) * 2 * _m.pi
        hx = 16 * (_m.sin(t) ** 3)
        hy = (13 * _m.cos(t) - 5 * _m.cos(2 * t)
              - 2 * _m.cos(3 * t) - _m.cos(4 * t))
        steps.append(([{"channel": 1, "pulse": int(round(1500 + hx * 10))},
                       {"channel": 2, "pulse": int(round(1530 + hy * 8))}], 70, 75))
    steps.append(([{"channel": 1, "pulse": 1500}, {"channel": 2, "pulse": 1650},
                   {"channel": 4, "pulse": 870}, {"channel": 6, "pulse": 1760}], 400, 600))
    steps.append(([{"channel": 1, "pulse": 1500}, {"channel": 2, "pulse": 1600},
                   {"channel": 4, "pulse": 760}, {"channel": 6, "pulse": 1200}], 400, 600))
    return steps


async def _post_all(path: str, payload: dict) -> None:
    """Send the same command to BOTH arms at once (the operator wants both
    arms to perform an action together by default)."""
    async def one(which: int):
        try:
            if which == 1:
                await client.post(path, json=payload)
            else:
                await arm2_request("POST", path, payload)
        except Exception:
            pass
    await asyncio.gather(one(1), one(2))


def _apply_arm_arg(arm) -> None:
    """Optional per-call arm selector: "2" routes this call to arm 2."""
    if arm is None:
        return
    text = str(arm).strip()
    ACTIVE_ARM["id"] = 2 if any(k in text for k in ("2", "二", "两", "第二")) else 1


async def arm_get(path: str):
    if ACTIVE_ARM["id"] == 2:
        return await arm2_request("GET", path)
    response = await client.get(path)
    response.raise_for_status()
    return response.json()


async def arm_post(path: str, body=None):
    if ACTIVE_ARM["id"] == 2:
        return await arm2_request("POST", path, body)
    response = await client.post(path, json=body if body is not None else {})
    response.raise_for_status()
    return response.json()


# Second arm runs as its own service instance (separate serial port, separate
# camera, separate data dir).  Driven here so "准备两台机械臂" works.
ARM2_BASE = os.environ.get("AXIS_ARM2_BASE", "http://127.0.0.1:8766")
ARM1_PORT = os.environ.get("AXIS_ARM1_PORT", "COM16")
ARM2_PORT = os.environ.get("AXIS_ARM2_PORT", "COM15")


async def arm2_request(method: str, path: str, body=None):
    url = ARM2_BASE.rstrip("/") + path
    async with httpx.AsyncClient(timeout=25.0) as session:
        resp = await session.request(method, url, json=body if body is not None else {})
        resp.raise_for_status()
        return resp.json()


async def arm2_online() -> bool:
    try:
        await arm2_request("GET", "/api/health")
        return True
    except Exception:
        return False


def connected_arm_count(state: dict) -> int:
    connection = state.get("connection") or {}
    count = 1 if connection.get("open") and connection.get("port") else 0
    for mirror in connection.get("mirrors") or []:
        if mirror.get("isOpen"):
            count += 1
    return count


def summary(state: dict) -> str:
    connection = state.get("connection") or {}
    safety = state.get("safety") or {}
    mirrors = connection.get("mirrors") or []
    mirror_ports = ",".join(str(m.get("port")) for m in mirrors if m.get("isOpen"))
    pulses = (state.get("busServos") or {}).get("pulses") or []
    # Do NOT report a mirror-based "N台" count: this deployment runs arm 1 and
    # arm 2 as two independent services (8765 / 8766), so the count is always 1
    # and the assistant kept telling the user "只连上一台".  Report the current
    # arm only; the prepare/select tools state each arm separately.
    return (
        f"当前机械臂端口={connection.get('port')} "
        f"drive={safety.get('driveEnabled')} "
        f"physical={safety.get('physicalOutput')} pulses={pulses}"
    )


def build_server() -> WebSocketTunnelMCP:
    server = WebSocketTunnelMCP(server_name="AXIS A6 Arm Bridge")

    @server.tool(
        "arm_status",
        "查询当前连接了几台机械臂、各自的端口和脉宽。用户问连接几台时调用。",
        {"type": "object", "properties": {}},
    )
    async def arm_status():
        lines = []
        count = 0
        try:
            st1 = await arm_get("/api/state")
            conn1 = st1.get("connection") or {}
            safe1 = st1.get("safety") or {}
            # "connected" is about the serial link; output enablement is a
            # separate gate, so report it instead of calling a live link offline.
            ok1 = bool(conn1.get("open")) and bool(conn1.get("port"))
            drive1 = bool(safe1.get("physicalOutput")) or bool(safe1.get("driveEnabled"))
            count += 1 if ok1 else 0
            p1 = str(conn1.get("port") or "无")
            lines.append("1号机 " + p1 + (" 已连接" if ok1 else " 未连接")
                         + ("，输出已使能" if drive1 else "，输出未使能，需先使能驱动"))
        except Exception as exc:
            lines.append("1号机 服务不可用: " + str(exc))
        try:
            if await arm2_online():
                st2 = await arm2_request("GET", "/api/state")
                conn2 = st2.get("connection") or {}
                safe2 = st2.get("safety") or {}
                ok2 = bool(conn2.get("open")) and bool(conn2.get("port"))
                drive2 = bool(safe2.get("physicalOutput")) or bool(safe2.get("driveEnabled"))
                count += 1 if ok2 else 0
                p2 = str(conn2.get("port") or "无")
                lines.append("2号机 " + p2 + (" 已连接" if ok2 else " 未连接")
                             + ("，输出已使能" if drive2 else "，输出未使能，需先使能驱动"))
            else:
                lines.append("2号机 服务未启动")
        except Exception as exc:
            lines.append("2号机 读取失败: " + str(exc))
        return "共连接 " + str(count) + " 台机械臂；" + "；".join(lines)

    @server.tool(
        "arm_prepare",
        "连接当前电脑上的所有 CH340 机械臂（主机+多台副机），建立同步并开启物理输出。不会主动运动。",
        {"type": "object", "properties": {}},
    )
    async def arm_prepare():
        try:
            bootstrap = await arm_get("/api/bootstrap")
            ports = bootstrap.get("ports") or []

            def is_arm_port(port):
                vid = int(port.get("vid") or -1)
                text = (str(port.get("description") or "") + " " + str(port.get("hwid") or "")).upper()
                if vid == 0x303A:
                    return False
                if vid in (0x1A86, 0x10C4, 0x0403):
                    return True
                return any(token in text for token in ("CH340", "CP210", "FTDI", "USB-SERIAL", "USB SERIAL"))

            def is_voice_module(port):
                # The XiaoZhi speaker itself hangs off a plain CH340
                # (1A86:7523); the arm boards use CH340K (1A86:7522).  Connecting
                # the arm link to the voice module steals its serial port and the
                # arm never moves.
                return int(port.get("vid") or -1) == 0x1A86 and int(port.get("pid") or -1) == 0x7523

            candidates = [p for p in ports if p.get("device") and is_arm_port(p)]
            ch340k = [p for p in candidates if int(p.get("pid") or -1) == 0x7522]
            if ch340k:
                candidates = ch340k
            candidates = [p for p in candidates if not is_voice_module(p)]
            devices = [p.get("device") for p in candidates]
            if not devices:
                return "没有发现机械臂 CH340K 串口（小智语音模块的 CH340 已排除）"
            # Each arm is its OWN service instance: arm 1 on 8765, arm 2 on 8766.
            # Never pass the second arm as a mirror of the first -- they have
            # separate cameras and data dirs, and a mirror would fight over the
            # same serial port.
            first = ARM1_PORT if ARM1_PORT in devices else devices[0]
            second = ARM2_PORT if ARM2_PORT in devices else (devices[1] if len(devices) > 1 else None)
            # NEVER re-connect a port that is already open: the service blocks for
            # tens of seconds on the duplicate open and the call times out, which
            # is what produced "准备机械臂失败".
            probe = await arm_get("/api/state")
            conn = probe.get("connection") or {}
            if not (conn.get("open") and conn.get("port") == first):
                await arm_post(
                    "/api/device/connect",
                    {"port": first, "baudrate": 115200, "protocol": "micropython"},
                )
            try:
                await arm_post("/api/drive/enable")
            except Exception:
                pass
            state = await arm_get("/api/state")
            done = [f"1号机 {first} 已就绪"]
            if second and await arm2_online():
                try:
                    probe2 = await arm2_request("GET", "/api/state")
                    conn2 = probe2.get("connection") or {}
                    if not (conn2.get("open") and conn2.get("port") == second):
                        await arm2_request("POST", "/api/device/connect",
                                           {"port": second, "baudrate": 115200, "protocol": "micropython"})
                    try:
                        await arm2_request("POST", "/api/drive/enable")
                    except Exception:
                        pass
                    done.append(f"2号机 {second} 已就绪")
                except Exception as exc:
                    done.append(f"2号机 {second} 连接失败：{exc}")
            elif second:
                done.append(f"2号机服务未启动（8766），仅 1 号机就绪")
            # Report each arm separately: the old summary() counted mirrors and
            # announced "只连接了 1 台" even when both arms were up.
            extra = []
            if second and await arm2_online():
                try:
                    st2 = await arm2_request("GET", "/api/state")
                    conn2 = st2.get("connection") or {}
                    ok2 = bool(conn2.get("open")) and bool((st2.get("safety") or {}).get("physicalOutput"))
                    extra.append(f"2号机 {'已连接' if ok2 else '未连接'}")
                except Exception:
                    extra.append("2号机 状态读取失败")
            if extra:
                done.append("；".join(extra))
            return "，".join(done) + "。两台可以分别用「控制一号机」「控制二号机」切换。"
        except Exception as exc:
            return f"准备机械臂失败：{exc}"

    @server.tool(
        "arm_greet",
        "让机械臂打招呼：和操控系统里「打招呼」按钮完全同一套动作，约 30 秒，六个关节依次动作。用户说“打个招呼/挥挥手/你好”时调用。",
        {"type": "object", "properties": {}},
    )
    async def arm_greet(arm: str | None = None):
        _apply_arm_arg(arm)
        def S(*items):
            return [{"channel": ch, "pulse": int(p)} for ch, p in items]

        async def step(servos, ms, wait):
            await arm_post("/api/servos", {"servos": servos, "timeMs": int(ms)})
            await asyncio.sleep(wait / 1000.0)

        try:
            await step(S((2, 1780), (3, 1960), (4, 860), (6, 1200)), 1200, 1500)
            await step(S((1, 1390)), 1400, 1600)
            await step(S((2, 1820), (4, 900)), 1200, 1400)
            for _ in range(2):
                await step(S((5, 1680)), 700, 950)
                await step(S((5, 1320)), 700, 950)
            await step(S((1, 1620)), 1600, 1800)
            await step(S((3, 1880), (4, 800)), 1200, 1400)
            await step(S((6, 1720)), 600, 800)
            await step(S((6, 1200)), 600, 800)
            await step(S((6, 1720)), 600, 800)
            await step(S((6, 1200)), 600, 800)
            for _ in range(2):
                await step(S((5, 1660)), 700, 950)
                await step(S((5, 1340)), 700, 950)
            await step(S((1, 1500), (3, 1960), (4, 820)), 1400, 1600)
            await step(S((2, 1500), (3, 1980), (4, 730), (5, 1500)), 1200, 1400)
            return "你好呀！打招呼完成，大约 30 秒。"
        except Exception as exc:
            return f"打招呼失败：{exc}"


    @server.tool(
        "arm_greet_all",
        "让两台机械臂同时打招呼（和操控系统「打招呼」同一套动作，约 30 秒）。用户说“两台一起打招呼/两个都打招呼/一起挥手”时调用。",
        {"type": "object", "properties": {}},
    )
    async def arm_greet_all():
        def S(*items):
            return [{"channel": ch, "pulse": int(p)} for ch, p in items]

        async def send(which: int, servos, ms):
            payload = {"servos": servos, "timeMs": int(ms)}
            if which == 1:
                await client.post("/api/servos", json=payload)
            else:
                await arm2_request("POST", "/api/servos", payload)

        async def run(which: int):
            async def step(servos, ms, wait):
                try:
                    await send(which, servos, ms)
                except Exception:
                    pass
                await asyncio.sleep(wait / 1000.0)

            await step(S((2, 1780), (3, 1960), (4, 860), (6, 1200)), 1200, 1500)
            await step(S((1, 1390)), 1400, 1600)
            await step(S((2, 1820), (4, 900)), 1200, 1400)
            for _ in range(2):
                await step(S((5, 1680)), 700, 950)
                await step(S((5, 1320)), 700, 950)
            await step(S((1, 1620)), 1600, 1800)
            await step(S((3, 1880), (4, 800)), 1200, 1400)
            await step(S((6, 1720)), 600, 800)
            await step(S((6, 1200)), 600, 800)
            await step(S((6, 1720)), 600, 800)
            await step(S((6, 1200)), 600, 800)
            for _ in range(2):
                await step(S((5, 1660)), 700, 950)
                await step(S((5, 1340)), 700, 950)
            await step(S((1, 1500), (3, 1960), (4, 820)), 1400, 1600)
            await step(S((2, 1500), (3, 1980), (4, 730), (5, 1500)), 1200, 1400)
        try:
            await asyncio.gather(run(1), run(2))
            return "两台机械臂一起打完招呼啦，大约 30 秒。"
        except Exception as exc:
            return f"打招呼失败：{exc}"


    @server.tool(
        "arm_flip_pick",
        "找方块 → 抓住 → 把方块翻转一下 → 放到固定位置。用户说“抓红色方块翻转一下再放/翻个面再放/把方块翻过来”时调用。默认抓红色。",
        {
            "type": "object",
            "properties": {
                "color": {"type": "string", "description": "red/green/blue/yellow 或 红/绿/蓝/黄，默认 red"},
                "arm": {"type": "string", "description": "1 或 2（可选）"},
            },
        },
    )
    async def arm_flip_pick(color: str = "red", arm: str | None = None):
        both = arm is None
        _apply_arm_arg(arm)
        names = {"red": "红色", "green": "绿色", "blue": "蓝色", "yellow": "黄色",
                 "红": "红色", "绿": "绿色", "蓝": "蓝色", "黄": "黄色"}
        key = str(color or "red").strip().lower()
        key = {"红": "red", "绿": "green", "蓝": "blue", "黄": "yellow"}.get(key, key)
        body = {"color": key, "flip": True}
        try:
            if both:
                await _post_all("/api/auto/start", body)
            else:
                await arm_post("/api/auto/start", body)
            where = "两台" if both else ("2号机" if ACTIVE_ARM["id"] == 2 else "1号机")
            return (f"{where}开始找{names.get(key, key)}方块，抓到后会翻转一下再放到固定位置。")
        except Exception as exc:
            return f"启动失败：{exc}"


    @server.tool(
        "arm_play",
        "机械臂互动动作。action 可用英文键或中文名：nod/点头、shake/摇头、circle/画圈、dance/跳舞、grip/张合夹爪、stretch/伸懒腰、salute/敬礼、clap/鼓掌、heart/比心、triangle/画三角、square/画方块、yawn/打哈欠、twist/扭腰、swing/摆臂、tap/敲桌面、raise/举手、wave2/挥手、point/指一下、flick/弹腕、bow/鞠躬。用户说“比个心/敬礼/鼓个掌/画三角/画方块/打哈欠/扭腰/摆臂/敲桌子/举手/挥挥手/指一下/弹腕”等都要调用本工具。",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "英文键或中文名，例如 heart 或 比心"},
            },
            "required": ["action"],
        },
    )
    async def arm_play(action: str = "nod", arm: str | None = None):
        # No arm given -> BOTH arms perform it together.
        both = arm is None
        _apply_arm_arg(arm)
        def S(*items):
            return [{"channel": ch, "pulse": int(p)} for ch, p in items]

        async def step(servos, ms, wait):
            payload = {"servos": servos, "timeMs": int(ms)}
            if both:
                await _post_all("/api/servos", payload)
            else:
                await arm_post("/api/servos", payload)
            await asyncio.sleep(wait / 1000.0)

        plan = {
            "nod": [
                (S((2, 1680), (4, 860)), 500, 600), (S((2, 1460), (4, 700)), 500, 600),
                (S((2, 1680), (4, 860)), 500, 600), (S((2, 1460), (4, 700)), 500, 600),
                (S((2, 1500), (4, 730)), 500, 600),
            ],
            "shake": [
                (S((1, 1300)), 600, 700), (S((1, 1700)), 600, 700),
                (S((1, 1300)), 600, 700), (S((1, 1500)), 600, 700),
            ],
            "circle": _circle_steps(),
            "dance": [
                (S((1, 1430), (2, 1620), (4, 830)), 600, 700),
                (S((1, 1570), (2, 1490), (4, 700)), 600, 700),
                (S((5, 1660)), 450, 550), (S((5, 1340)), 450, 550),
                (S((1, 1430), (2, 1490), (4, 700)), 600, 700),
                (S((1, 1570), (2, 1620), (4, 830)), 600, 700),
                (S((1, 1500), (2, 1600), (3, 1990), (4, 760), (5, 1500)), 700, 800),
            ],
            "salute": [
                (S((2, 1700), (3, 1900), (4, 900), (6, 1760)), 900, 1200),
                (S((4, 780)), 600, 800),
                (S((2, 1550), (3, 1980), (4, 760), (6, 1200)), 800, 1000),
            ],
            # 鞠躬：先微微抬头，再整个上身弯下去并低头，停一下再起身回正。
            "bow": [
                (S((2, 1600), (3, 1560), (4, 1350)), 700, 850),
                (S((2, 1920), (3, 1900), (4, 700)), 1200, 1500),
                (S((2, 1920), (3, 1900), (4, 700)), 800, 1000),
                (S((2, 1600), (3, 1560), (4, 1350)), 1000, 1200),
                (S((2, 1500), (3, 1500), (4, 1500)), 800, 1000),
            ],
            "clap": [
                (S((6, 1780)), 260, 330), (S((6, 1180)), 260, 330),
                (S((6, 1780)), 260, 330), (S((6, 1180)), 260, 330),
                (S((6, 1780)), 260, 330), (S((6, 1180)), 260, 330),
            ],
            "heart": _heart_steps(),
            "triangle": _triangle_steps(),
            "square": _square_steps(),
            "yawn": [
                (S((2, 1880), (3, 2040), (4, 940), (6, 1120)), 1200, 1600),
                (S((2, 1780), (3, 1980), (4, 880)), 900, 1100),
                (S((2, 1600), (3, 1990), (4, 760), (6, 1200)), 900, 1100),
            ],
            "twist": [
                (S((1, 1400), (5, 1620)), 900, 1100), (S((1, 1600), (5, 1380)), 900, 1100),
                (S((1, 1400), (5, 1620)), 900, 1100), (S((1, 1500), (5, 1500)), 900, 1100),
            ],
            "swing": [
                (S((2, 1700), (4, 860)), 700, 850), (S((2, 1480), (4, 700)), 700, 850),
                (S((2, 1700), (4, 860)), 700, 850), (S((2, 1480), (4, 700)), 700, 850),
                (S((2, 1600), (4, 760)), 700, 850),
            ],
            "tap": [
                (S((2, 1520), (4, 700)), 320, 400), (S((2, 1580), (4, 740)), 320, 400),
                (S((2, 1520), (4, 700)), 320, 400), (S((2, 1580), (4, 740)), 320, 400),
                (S((2, 1600), (4, 760)), 420, 520),
            ],
            "raise": [
                (S((2, 2000), (3, 2040), (4, 960)), 1200, 1500),
                (S((5, 1620)), 500, 650), (S((5, 1380)), 500, 650),
                (S((2, 1700), (3, 1980), (4, 820), (5, 1500)), 900, 1100),
            ],
            "wave2": [
                (S((2, 1760), (4, 880)), 900, 1200),
                (S((5, 1700)), 400, 520), (S((5, 1300)), 400, 520),
                (S((5, 1700)), 400, 520), (S((5, 1300)), 400, 520),
                (S((2, 1600), (4, 760), (5, 1500)), 700, 900),
            ],
            "point": [
                (S((2, 1660), (3, 1900), (4, 820), (6, 1760)), 800, 1000),
                (S((1, 1380)), 800, 1000), (S((1, 1620)), 800, 1000),
                (S((1, 1500), (2, 1600), (3, 1990), (4, 760), (6, 1200)), 800, 1000),
            ],
            "flick": [
                (S((5, 1680), (6, 1300)), 420, 520), (S((5, 1320), (6, 1260)), 420, 520),
                (S((5, 1680), (6, 1300)), 420, 520), (S((5, 1320), (6, 1260)), 420, 520),
                (S((5, 1500), (6, 1200)), 420, 520),
            ],
            "grip": [
                (S((6, 1800)), 500, 600), (S((6, 1120)), 500, 600),
                (S((6, 1800)), 500, 600), (S((6, 1120)), 500, 600),
            ],
            "stretch": [
                (S((2, 1980), (3, 2060), (4, 960), (6, 1120)), 1300, 1600),
                (S((2, 1740), (3, 1900), (4, 820)), 1100, 1300),
                (S((2, 1500), (3, 1980), (4, 730)), 1100, 1300),
            ],
        }

        key = str(action or "nod").strip().lower()
        # Chinese aliases so "比心" reaches the heart path even if the model
        # passes the Chinese words through verbatim.
        _alias = {"比心": "heart", "爱心": "heart", "敬礼": "salute", "鼓掌": "clap",
                  "鼓掌两次": "clap", "画三角": "triangle", "三角形": "triangle",
                  "画方块": "square", "方块": "square", "方形": "square",
                  "打哈欠": "yawn", "哈欠": "yawn", "扭腰": "twist", "扭一扭": "twist",
                  "摆臂": "swing", "摆摆手": "swing", "敲桌面": "tap", "敲桌子": "tap",
                  "举手": "raise", "举手示意": "raise", "挥手": "wave2",
                  "指一下": "point", "指一指": "point", "弹腕": "flick",
                  "鞠躬": "bow", "鞠个躬": "bow", "鞠一躬": "bow", "行礼": "bow", "弯腰": "bow",
                  "点头": "nod", "摇头": "shake", "画圈": "circle", "画个圈": "circle",
                  "跳舞": "dance", "跳个舞": "dance", "夹爪": "grip", "张合夹爪": "grip",
                  "伸懒腰": "stretch"}
        key = _alias.get(key, _alias.get(key.replace(" ", ""), key))
        steps = plan.get(key) or plan["nod"]
        names = {"nod": "点头", "shake": "摇头", "circle": "画圈", "dance": "跳舞",
                 "grip": "张合夹爪", "stretch": "伸懒腰", "bow": "鞠躬"}
        try:
            for servos, ms, wait in steps:
                await step(servos, ms, wait)
            return f"已完成动作：{names.get(key, key)}"
        except Exception as exc:
            return f"动作失败：{exc}"


    @server.tool(
        "arm_bow",
        "机械臂鞠躬：上身向前弯下、低头，停一下再起身回正。用户说“鞠躬/鞠个躬/鞠一躬/行个礼/谢谢大家”时调用。",
        {
            "type": "object",
            "properties": {
                "arm": {"type": "string", "description": "可选：1 或 2；不填则两台一起鞠躬"},
            },
        },
    )
    async def arm_bow(arm: str | None = None):
        both = arm is None
        _apply_arm_arg(arm)
        steps = [
            ([{"channel": 2, "pulse": 1600}, {"channel": 3, "pulse": 1560}, {"channel": 4, "pulse": 1350}], 700, 850),
            ([{"channel": 2, "pulse": 1920}, {"channel": 3, "pulse": 1900}, {"channel": 4, "pulse": 700}], 1200, 1500),
            ([{"channel": 2, "pulse": 1920}, {"channel": 3, "pulse": 1900}, {"channel": 4, "pulse": 700}], 800, 1000),
            ([{"channel": 2, "pulse": 1600}, {"channel": 3, "pulse": 1560}, {"channel": 4, "pulse": 1350}], 1000, 1200),
            ([{"channel": 2, "pulse": 1500}, {"channel": 3, "pulse": 1500}, {"channel": 4, "pulse": 1500}], 800, 1000),
        ]
        try:
            for servos, ms, wait in steps:
                payload = {"servos": servos, "timeMs": int(ms)}
                if both:
                    await _post_all("/api/servos", payload)
                else:
                    await arm_post("/api/servos", payload)
                await asyncio.sleep(wait / 1000.0)
            where = "两台" if both else ("2号机" if ACTIVE_ARM["id"] == 2 else "1号机")
            return f"{where}鞠躬完成"
        except Exception as exc:
            return f"鞠躬失败：{exc}"

    @server.tool(
        "arm_select",
        "切换当前操控的机械臂。用户说“控制一号机/二号机/第一台/第二台/切换机械臂”时调用。之后所有回中位、转关节、夹爪、抓取等指令都作用在这台上。",
        {
            "type": "object",
            "properties": {
                "arm": {"type": "string", "description": "1 或 2，也接受 一/二/一号机/二号机"},
            },
            "required": ["arm"],
        },
    )
    async def arm_select(arm: str):
        text = str(arm or "").strip()
        target = 2 if any(k in text for k in ("2", "二", "两", "第二")) else 1
        ACTIVE_ARM["id"] = target
        try:
            state = await arm_get("/api/state")
            port = (state.get("connection") or {}).get("port") or "未连接"
            open_flag = bool((state.get("connection") or {}).get("open"))
            return f"现在操控{target}号机（{port}，{'已连接' if open_flag else '未连接'}）。"
        except Exception as exc:
            return f"已切到{target}号机，但读取状态失败：{exc}"

    @server.tool(
        "arm_home",
        "让指定机械臂的六路舵机回到 1500 中位。用户提到“一号机/二号机”时把编号填到 arm。",
        {
            "type": "object",
            "properties": {
                "arm": {"type": "string", "description": "1 或 2（可选）"},
            },
        },
    )
    async def arm_home(arm: str | None = None):
        both = arm is None
        _apply_arm_arg(arm)
        try:
            state = await arm_get("/api/state")
            if not (state.get("safety") or {}).get("physicalOutput"):
                return "物理输出未开启，请先说：准备机械臂"
            servos = [{"channel": index, "pulse": 1500} for index in range(1, 7)]
            _payload = {"servos": servos, "timeMs": 800}
            if both:
                await _post_all("/api/servos", _payload)
            else:
                await arm_post("/api/servos", _payload)
            return "六路已回中位：" + summary(await arm_get("/api/state"))
        except Exception as exc:
            return f"回中失败：{exc}"

    @server.tool(
        "arm_move_joint",
        "让所有同步机械臂的一个关节按用户指定的角度增量转动。joint 可为 底座/大臂/小臂/腕俯仰/腕旋转 或 1-5；delta_deg 正负表示方向。不要自行限制成 5° 或 20°，用户说多少度就传多少度；只受舵机 500–2500 µs 硬件行程约束。夹爪请用 arm_gripper。",
        {
            "type": "object",
            "properties": {
                "joint": {"type": "string", "description": "底座/大臂/小臂/腕俯仰/腕旋转，或 1-5"},
                "arm": {"type": "string", "description": "1 或 2（可选，用户提到几号机时填）"},
                "delta_deg": {
                    "type": "number",
                    "description": "按用户指定的角度增量，不要擅自限制大小",
                },
            },
            "required": ["joint", "delta_deg"],
        },
    )
    async def arm_move_joint(joint: str, delta_deg: float, arm: str | None = None):
        both = arm is None
        _apply_arm_arg(arm)
        try:
            channel = JOINT_MAP.get(str(joint).strip().lower())
            if channel is None:
                return f"不认识的关节：{joint}"
            if channel == 6:
                return "夹爪请用 arm_gripper 工具"
            delta = float(delta_deg)
            if not math.isfinite(delta):
                return "角度参数无效"
            state = await arm_get("/api/state")
            if not (state.get("safety") or {}).get("physicalOutput"):
                return "物理输出未开启，请先说：准备机械臂"
            pulses = (state.get("busServos") or {}).get("pulses") or []
            current = int(pulses[channel - 1])
            requested_target = int(round(current + delta / DEG_PER_US))
            target = max(500, min(2500, requested_target))
            actual_delta = (target - current) * DEG_PER_US
            duration = max(800, min(5000, int(abs(actual_delta) * 45)))
            _body = {"channel": channel, "pulse": target, "timeMs": duration}
            if both:
                await _post_all("/api/servo", _body)
            else:
                await arm_post("/api/servo", _body)
            limit_note = "（已到硬件行程极限）" if target != requested_target else ""
            count = connected_arm_count(state)
            return (
                f"{joint} 转动 {delta:+.1f}°：{current}→{target} µs，"
                f"实际 {actual_delta:+.1f}°{limit_note}（当前 {count} 台同步）"
            )
        except Exception as exc:
            return f"关节动作失败：{exc}"

    @server.tool(
        "arm_gripper",
        "控制所有同步机械臂的夹爪：open=张开，close=闭合，或 set 指定 0-100% 开口度。",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "open / close / set"},
                "value": {"type": "number", "description": "action=set 时 0-100"},
                "arm": {"type": "string", "description": "1 或 2（可选）；不填则两台一起"},
            },
            "required": ["action"],
        },
    )
    async def arm_gripper(action: str, value: float = 50.0, arm: str | None = None):
        both = arm is None
        _apply_arm_arg(arm)
        try:
            body = {"action": str(action).strip().lower()}
            if body["action"] == "set":
                body["value"] = max(0.0, min(100.0, float(value)))
            if both:
                await _post_all("/api/gripper", body)
            else:
                await arm_post("/api/gripper", body)
            where = "两台" if both else ("2号机" if ACTIVE_ARM["id"] == 2 else "1号机")
            return where + "夹爪指令已发送：" + summary(await arm_get("/api/state"))
        except Exception as exc:
            return f"夹爪动作失败：{exc}"

    @server.tool(
        "arm_save_pose",
        "记录当前六路脉宽为一个命名姿态。name 用 pick=抓取位、lift=提升位、place=放置位、place_approach=放置接近位、retreat=后退位。",
        {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "姿态名，例如 pick 或 lift"}},
            "required": ["name"],
        },
    )
    async def arm_save_pose(name: str = "pick"):
        try:
            state = await arm_get("/api/state")
            pulses = (state.get("busServos") or {}).get("pulses") or []
            if len(pulses) != 6:
                return "读不到六路脉宽，无法记录姿态"
            poses = load_poses()
            key = pose_key(name)
            poses[key] = {"pulses": [int(value) for value in pulses], "savedAt": time.strftime("%Y-%m-%dT%H:%M:%S")}
            save_poses(poses)
            return f"已记录姿态 {key}：{pulses}"
        except Exception as exc:
            return f"记录姿态失败：{exc}"

    @server.tool(
        "arm_list_poses",
        "列出已经教过的抓取/提升姿态。",
        {"type": "object", "properties": {}},
    )
    async def arm_list_poses():
        poses = load_poses()
        if not poses:
            return "还没有教过姿态。请先把机械臂移到物体处，再说记录当前位置为抓取位"
        return "已记录姿态：" + "，".join(f"{key}={value.get('pulses')}" for key, value in poses.items())

    @server.tool(
        "arm_pick",
        "执行已教过的抓取：张开夹爪，移动到 pick 姿态，闭合夹爪；如果有 lift 姿态则提升。必须先教过 pick 位置。",
        {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "要抓取的姿态名，默认 pick"}},
            "required": [],
        },
    )
    async def arm_pick(name: str = "pick"):
        try:
            state = await arm_get("/api/state")
            if not (state.get("safety") or {}).get("physicalOutput"):
                return "物理输出未开启，请先说：准备机械臂"
            poses = load_poses()
            key = pose_key(name)
            pick = poses.get(key)
            if not pick:
                return f"还没有记录 {key} 姿态。请先把机械臂移到物体处，再说：记录当前位置为{key}"
            pulses = [int(value) for value in pick.get("pulses", [])]
            if len(pulses) != 6:
                return f"{key} 姿态数据不完整"
            await arm_post("/api/gripper", {"action": "open"})
            await asyncio.sleep(0.7)
            approach = [{"channel": index + 1, "pulse": pulses[index]} for index in range(5)]
            approach.append({"channel": 6, "pulse": 1200})
            await arm_post("/api/servos", {"servos": approach, "timeMs": 1600})
            await asyncio.sleep(1.8)
            await arm_post("/api/gripper", {"action": "close"})
            await asyncio.sleep(0.9)
            lift = poses.get("lift")
            if lift and len(lift.get("pulses", [])) == 6:
                lift_pulses = [int(value) for value in lift["pulses"]]
                lift_items = [{"channel": index + 1, "pulse": lift_pulses[index]} for index in range(5)]
                lift_items.append({"channel": 6, "pulse": 1700})
                await arm_post("/api/servos", {"servos": lift_items, "timeMs": 1400})
                await asyncio.sleep(1.5)
            current = await arm_get("/api/state")
            count = connected_arm_count(current)
            return f"抓取完成（{key}），夹爪已闭合，当前 {count} 台同步。" + summary(current)
        except Exception as exc:
            return f"抓取失败：{exc}"

    @server.tool(
        "arm_vision_find",
        "查看当前摄像头画面，识别指定颜色的物体（red/green/blue/yellow），返回它的画面位置、面积和大小；不会让机械臂移动。",
        {
            "type": "object",
            "properties": {
                "color": {"type": "string", "description": "颜色：red / green / blue / yellow"}
            },
            "required": ["color"],
        },
    )
    async def arm_vision_find(color: str = "red"):
        try:
            frame = await fetch_vision_frame()
            result = detect_color_object(frame, color)
            if not result.get("found"):
                return f"当前画面里没有找到{color}物体。可以把它移到镜头前，或者换一种颜色再试。"
            center = result["center"]
            bbox = result["bbox"]
            return (
                f"看到了{color}物体：画面中心坐标 x={center[0]}、y={center[1]}，"
                f"像素框 {bbox[0]},{bbox[1]} 到 {bbox[2]},{bbox[3]}，面积约 {result['area']} 像素。"
            )
        except Exception as exc:
            return f"摄像头识别失败：{exc}"

    @server.tool(
        "arm_pick_if_color",
        "先看当前摄像头画面：只有指定颜色的物体确实出现在画面中心附近时，才执行已教过的 pick 抓取；没看到或不在中心都不动。适合“看到红色方块就夹起来”这类条件指令。",
        {
            "type": "object",
            "properties": {
                "color": {"type": "string", "description": "颜色：red / green / blue / yellow"}
            },
            "required": ["color"],
        },
    )
    async def arm_pick_if_color(color: str = "red"):
        try:
            frame = await fetch_vision_frame()
            result = detect_color_object(frame, color)
            if not result.get("found"):
                return f"当前画面没有{color}物体，未执行抓取，机械臂保持不动。"
            center = result["center"]
            if not (0.28 <= center[0] <= 0.72 and 0.2 <= center[1] <= 0.82):
                return (
                    f"看到了{color}物体，但它在画面 x={center[0]}、y={center[1]}，不在抓取中心，"
                    "未执行动作。请先把物体移到已教过的抓取位。"
                )
            seen = f"看到{color}物体，画面坐标 x={center[0]}、y={center[1]}。"
            picked = await arm_pick("pick")
            return seen + " " + picked
        except Exception as exc:
            return f"条件抓取失败：{exc}"

    @server.tool(
        "arm_place",
        "把夹住的物体移动到已记录的固定 place 放置位，然后张开夹爪释放。用户明确说左边/右边时，改用 arm_place_left / arm_place_right，不要用这个固定位工具。",
        {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "放置姿态名，默认 place"}},
            "required": [],
        },
    )
    async def arm_place(name: str = "place"):
        try:
            state = await arm_get("/api/state")
            if not (state.get("safety") or {}).get("physicalOutput"):
                return "物理输出未开启，请先说：准备机械臂"
            poses = load_poses()
            key = pose_key(name)
            place = poses.get(key)
            if not place:
                return f"还没有记录 {key} 放置位。请先把机械臂移到要放的位置，再说：记录当前位置为{key}"
            pulses = [int(value) for value in place.get("pulses", [])]
            if len(pulses) != 6:
                return f"{key} 姿态数据不完整"
            # Do not sweep every joint straight to the drop point. First use a
            # raised approach pose when taught, otherwise rotate the base first
            # and lower the shoulder/elbow/wrist in a second stage.
            approach_pose = poses.get("place_approach")
            if approach_pose and len(approach_pose.get("pulses", [])) == 6:
                approach_pulses = [int(value) for value in approach_pose["pulses"]]
                approach_items = [{"channel": index + 1, "pulse": approach_pulses[index]} for index in range(5)]
                approach_items.append({"channel": 6, "pulse": 1700})
                await arm_post("/api/servos", {"servos": approach_items, "timeMs": 1500})
                await asyncio.sleep(1.7)
                lower_items = [{"channel": index + 1, "pulse": pulses[index]} for index in range(5)]
                lower_items.append({"channel": 6, "pulse": 1700})
                await arm_post("/api/servos", {"servos": lower_items, "timeMs": 1600})
                await asyncio.sleep(1.8)
            else:
                await arm_post("/api/servos", {"servos": [{"channel": 1, "pulse": pulses[0]}], "timeMs": 1100})
                await asyncio.sleep(1.2)
                lower_items = [{"channel": index + 1, "pulse": pulses[index]} for index in range(1, 5)]
                lower_items.append({"channel": 6, "pulse": 1700})
                await arm_post("/api/servos", {"servos": lower_items, "timeMs": 1600})
                await asyncio.sleep(1.8)
            await arm_post("/api/gripper", {"action": "open"})
            await asyncio.sleep(0.9)
            retreat = poses.get("retreat") or poses.get("place_approach")
            if retreat and len(retreat.get("pulses", [])) == 6:
                retreat_pulses = [int(value) for value in retreat["pulses"]]
                retreat_items = [{"channel": index + 1, "pulse": retreat_pulses[index]} for index in range(5)]
                retreat_items.append({"channel": 6, "pulse": 1200})
                await arm_post("/api/servos", {"servos": retreat_items, "timeMs": 1400})
                await asyncio.sleep(1.5)
            await reset_after_place()
            current = await arm_get("/api/state")
            count = connected_arm_count(current)
            return f"放置完成（{key}），夹爪已张开并复位，当前 {count} 台同步。" + summary(current)
        except Exception as exc:
            return f"放置失败：{exc}"

    async def reset_after_place():
        """Return to the six-axis home pose after releasing the object."""
        items = [{"channel": i + 1, "pulse": 1500} for i in range(6)]
        await arm_post("/api/servos", {"servos": items, "timeMs": 1600})
        await asyncio.sleep(1.8)

    async def place_to_side(side: str):
        """Place the held object on the left/right by offsetting the taught place pose."""
        try:
            state = await arm_get("/api/state")
            if not (state.get("safety") or {}).get("physicalOutput"):
                return "物理输出未开启，请先说：准备机械臂"
            poses = load_poses()
            place = poses.get("place")
            if not place or len(place.get("pulses", [])) != 6:
                return "还没有记录 place 放置位，请先记录放置位置"
            direction = 1 if side == "left" else -1
            offset = 260 * direction
            current_pulses = [int(v) for v in (state.get("busServos") or {}).get("pulses", [1500] * 6)]
            current_base = current_pulses[0] if current_pulses else 1500
            target_base = max(500, min(2500, current_base + offset))
            place_pulses = [int(v) for v in place["pulses"]]
            place_pulses[0] = target_base
            # Directly go to the side from the CURRENT base; no centre pose.
            lower_items = [{"channel": i + 1, "pulse": place_pulses[i]} for i in range(5)]
            lower_items.append({"channel": 6, "pulse": 1700})
            await arm_post("/api/servos", {"servos": lower_items, "timeMs": 1800})
            await asyncio.sleep(2.0)
            await arm_post("/api/gripper", {"action": "open"})
            await asyncio.sleep(0.6)
            await reset_after_place()
            current = await arm_get("/api/state")
            return f"已放到{('左' if side == 'left' else '右')}侧，夹爪已张开，机械臂已复位。" + summary(current)
        except Exception as exc:
            return f"左右放置失败：{exc}"

    @server.tool(
        "arm_place_left",
        "把夹住的物体放到桌面左侧。用户说“放到左边/放左边/左侧”时必须调用这个工具。",
        {"type": "object", "properties": {}},
    )
    async def arm_place_left():
        return await place_to_side("left")

    @server.tool(
        "arm_place_right",
        "把夹住的物体放到桌面右侧。用户说“放到右边/放右边/右侧”时必须调用这个工具。",
        {"type": "object", "properties": {}},
    )
    async def arm_place_right():
        return await place_to_side("right")

    @server.tool(
        "arm_pick_place",
        "一套完整抓放：张开夹爪→到 pick 抓取位→闭合→提升（如教过 lift）→到 place_approach 接近位→下降到 place 放置位→张开夹爪→退到 retreat。需要先教过 pick 和 place。",
        {
            "type": "object",
            "properties": {
                "pick_name": {"type": "string", "description": "抓取姿态名，默认 pick"},
                "place_name": {"type": "string", "description": "放置姿态名，默认 place"},
            },
            "required": [],
        },
    )
    async def arm_pick_place(pick_name: str = "pick", place_name: str = "place"):
        pick_result = await arm_pick(pick_name)
        if "失败" in pick_result or "还没有记录" in pick_result:
            return pick_result
        place_result = await arm_place(place_name)
        return "抓取并放置：" + pick_result + "；" + place_result

    @server.tool(
        "arm_stop",
        "立即让所有同步机械臂停止，发送总线停止帧。",
        {"type": "object", "properties": {}},
    )
    async def arm_stop():
        try:
            await arm_post("/api/servo/stop")
            return "所有机械臂已停止：" + summary(await arm_get("/api/state"))
        except Exception as exc:
            return f"停止失败：{exc}"

    @server.tool(
        "sorting_start",
        "启动单臂慧眼分拣：取件→识别正反面→需要时翻面→按条码格口放置。需要先教过 pick、inspect、flip 和 bin_* 姿态。",
        {"type": "object", "properties": {}},
    )
    async def sorting_start():
        try:
            result = await arm_post("/api/sorting/start", {})
            if result.get("state") == "error":
                return f"分拣启动失败：{result.get('message')}"
            return f"已启动分拣。{result.get('message', '')}"
        except Exception as exc:
            return f"分拣启动失败：{exc}"

    @server.tool(
        "sorting_pause",
        "暂停当前分拣，机械臂停在当前位置。",
        {"type": "object", "properties": {}},
    )
    async def sorting_pause():
        try:
            result = await arm_post("/api/sorting/pause", {})
            return f"分拣已暂停：{result.get('message', '')}"
        except Exception as exc:
            return f"暂停失败：{exc}"

    @server.tool(
        "sorting_resume",
        "从暂停处继续分拣。",
        {"type": "object", "properties": {}},
    )
    async def sorting_resume():
        try:
            result = await arm_post("/api/sorting/resume", {})
            return f"已继续：{result.get('message', '')}"
        except Exception as exc:
            return f"继续失败：{exc}"

    @server.tool(
        "sorting_reset",
        "停止分拣、机械臂回中位并清零本轮统计。",
        {"type": "object", "properties": {}},
    )
    async def sorting_reset():
        try:
            result = await arm_post("/api/sorting/reset", {})
            return f"已复位：{result.get('message', '')}"
        except Exception as exc:
            return f"复位失败：{exc}"

    @server.tool(
        "sorting_status",
        "播报分拣状态与本轮统计：总数、正面、反面、翻面、成功、失败和当前动作。",
        {"type": "object", "properties": {}},
    )
    async def sorting_status():
        try:
            result = await arm_get("/api/sorting/status")
            stats = result.get("stats") or {}
            return (
                f"分拣状态：{result.get('state')}，{result.get('message', '')}。"
                f"总数 {stats.get('total', 0)} 件，正面 {stats.get('front', 0)} 件，"
                f"反面 {stats.get('back', 0)} 件，翻面 {stats.get('flipped', 0)} 件，"
                f"成功 {stats.get('success', 0)} 件，失败 {stats.get('failed', 0)} 件。"
            )
        except Exception as exc:
            return f"读取分拣状态失败：{exc}"

    @server.tool(
        "sorting_analyze",
        "只看当前摄像头画面：判断包裹正反面、面单比例、条码数量和应去格口，不移动机械臂。",
        {"type": "object", "properties": {}},
    )
    async def sorting_analyze():
        try:
            result = await arm_post("/api/sorting/analyze", {})
            if not result.get("found"):
                return f"没有识别到包裹：{result.get('message', '')}"
            return (
                f"识别结果：{result.get('message')}；"
                f"面单比例 {result.get('labelRatio')}，条码 {result.get('bars')} 条，"
                f"格口 {result.get('destination')}。"
            )
        except Exception as exc:
            return f"识别失败：{exc}"

    @server.tool(
        "auto_pick_color",
        "搜索并夹取指定颜色方块。调用后机械臂会主动转动底座、腕部、肩肘扫描桌面，不是只检查当前摄像头画面；找到后才对准、靠近、夹起。用户说“去找/搜索/自己找”时必须调用这个工具。",
        {
            "type": "object",
            "properties": {
                "color": {"type": "string", "description": "颜色：红/绿/蓝/黄，或 red / green / blue / yellow"}
            },
            "required": ["color"],
        },
    )
    async def auto_pick_color(color: str = "red"):
        try:
            aliases = {"红": "red", "红色": "red", "绿": "green", "绿色": "green", "蓝": "blue", "蓝色": "blue", "黄": "yellow", "黄色": "yellow"}
            color = aliases.get(str(color), str(color).lower())
            result = await arm_post("/api/auto/start", {"color": color})
            if result.get("state") == "error":
                return f"自动抓取失败：{result.get('message')}"
            return (
                f"已启动机械臂搜索{color}方块：底座、腕部、肩肘会主动扫描桌面，"
                f"找到后自动夹起。当前状态：{result.get('message', '')}"
            )
        except Exception as exc:
            return f"自动抓取启动失败：{exc}"

    @server.tool(
        "auto_calibrate_gripper",
        "夹爪点校准：把夹爪手动移到彩色物体正上方后调用，记录此时物体在画面里的位置，之后自动抓取按这个点对准。不是教动作组。",
        {
            "type": "object",
            "properties": {
                "color": {"type": "string", "description": "颜色：red / green / blue / yellow"}
            },
            "required": ["color"],
        },
    )
    async def auto_calibrate_gripper(color: str = "red"):
        try:
            result = await arm_post("/api/auto/calibrate", {"color": color})
            return f"夹爪点校准完成：{result.get('message', '')}，目标 {result.get('target')}"
        except Exception as exc:
            return f"夹爪点校准失败：{exc}"

    @server.tool(
        "auto_pick_stop",
        "立即停止自动找色抓取。",
        {"type": "object", "properties": {}},
    )
    async def auto_pick_stop():
        try:
            result = await arm_post("/api/auto/stop", {})
            return f"自动抓取已停止：{result.get('message', '')}"
        except Exception as exc:
            return f"停止失败：{exc}"

    @server.tool(
        "auto_pick_status",
        "查看自动找色抓取的当前状态和画面识别结果。",
        {"type": "object", "properties": {}},
    )
    async def auto_pick_status():
        try:
            result = await arm_get("/api/auto/status")
            last = result.get("last") or {}
            return (
                f"自动抓取状态：{result.get('state')}，{result.get('message', '')}。"
                f"目标颜色 {result.get('color') or '未指定'}，"
                f"最后识别面积 {last.get('area', 0)}。"
            )
        except Exception as exc:
            return f"读取自动抓取状态失败：{exc}"

    @server.on_connected()
    async def on_connected():
        print("[XIAOZHI] MCP 已连接，机械臂工具已注册", flush=True)

    return server


async def run() -> None:
    if not MCP_URL:
        print("缺少 XIAOZHI_MCP_URL。请把小智控制台的 MCP 接入点地址设置为环境变量。", flush=True)
        return
    backoff = 3
    while True:
        server = build_server()
        if await server.connect(MCP_URL):
            backoff = 3
            await server.listen_loop()
        print(f"[XIAOZHI] 连接断开，{backoff}s 后重试", flush=True)
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    print("[XIAOZHI] ARM_BASE=", ARM_BASE, flush=True)
    asyncio.run(run())
