"""Keep the whole AXIS A6 stack alive: arm services, camera streams, voice bridge.

One long-lived loop.  Everything it manages is idempotent and serial-number /
PID based, so a USB replug or a crashed process is repaired without touching
Windows settings, and without a human re-running the startup scripts.

What it restores automatically
  * arm services on 8765 / 8766 (restarted with the same environment)
  * the serial link of each arm (CH340K boards picked by USB PID)
  * the drive/物理输出 state that was enabled before a restart
  * camera streams on 8101 / 8102 (pinned to the camera USB serial numbers)
  * the XiaoZhi MCP bridge process

It never re-connects an arm that is already open, and it never touches an arm
whose auto-pick is running, so it cannot fight the operator.
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LOG = ROOT / "logs" / "system_supervisor.log"

INTERVAL = 8.0
# Camera USB serial numbers are per machine: override them in the environment
# when this runs on another robot.  8101 = left arm camera, 8102 = right.
# 8101 is served to arm 1 (8765) and must be the camera BOLTED to arm 1.
# Verified with an ego-motion test: move arm 1, the camera on it sees the whole
# scene swing.  (An earlier swap had these two serials the other way round,
# which made every pick use the other arm's camera.)
CAM_STREAMS = [
    (8101, os.environ.get("AXIS_CAM1_SERIAL", "315E34473532")),
    (8102, os.environ.get("AXIS_CAM2_SERIAL", "3180345E3532")),
]
CAM_FAILS_TO_RESTART = 2
ARM_SERVICES = [
    (8765, {"AXIS_GRASP_DIR": str(ROOT / "data")}),
    (8766, {
        "AXIS_CAMERA_URL": "http://127.0.0.1:8102/snapshot",
        "AXIS_DATA_DIR": str(ROOT / "data_arm2"),
        # Both arms share ONE set of grasp parameters (offsets, backoff, learned
        # knobs, jaw point, roll sign): the operator wants arm 2 to behave
        # exactly like arm 1, so a successful tuning on either arm applies to
        # both.
        "AXIS_GRASP_DIR": str(ROOT / "data"),
    }),
]
ARM_PID = 0x7522

_connect_lock = threading.Lock()
_connecting = set()
_last_drive = {}
_last_restart = {}
RESTART_COOLDOWN = 30.0
_VOICE_RESTART_COOLDOWN = 20.0
_MUTEX_HANDLE = None


def acquire_single_instance(name: str) -> bool:
    """Return False when another process already owns the named mutex."""
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            return False
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + message + "\n")


def request(url, payload=None, timeout=8):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"},
        method="POST" if payload is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def health(port):
    try:
        return request(f"http://127.0.0.1:{port}/api/health", timeout=3).get("service") == "axis-a6"
    except Exception:
        return False


def state(port):
    try:
        return request(f"http://127.0.0.1:{port}/api/state", timeout=5)
    except Exception:
        return {}


_PS_QUERY = (
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
    "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
)


def python_processes():
    try:
        # PowerShell 5.1 writes the JSON as UTF-8.  With text=True Python
        # decodes it with the GBK console code page, and any Chinese path in a
        # command line (this project lives under D:\机械臂操控系统) kills the
        # reader thread.  stdout then arrives empty, so every process looked
        # dead and the supervisor spawned a new copy every 8 s until Windows
        # ran out of commit.  Decode bytes explicitly instead.
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_QUERY],
            capture_output=True, timeout=25,
        )
        output = (result.stdout or b"").decode("utf-8", "replace").strip()
    except Exception:
        return []
    if not output:
        return []
    try:
        data = json.loads(output)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    return [(int(item.get("ProcessId")), item.get("CommandLine") or "") for item in data]


def kill(pid):
    try:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, timeout=15)
    except Exception:
        pass


def spawn(name, args, env_extra=None):
    environment = os.environ.copy()
    # Cap BLAS threads for every child: numpy would otherwise commit ~790 MB
    # per process on this 24-core box.
    environment.setdefault("OPENBLAS_NUM_THREADS", "1")
    environment.setdefault("OMP_NUM_THREADS", "1")
    environment.setdefault("MKL_NUM_THREADS", "1")
    environment.update({k: str(v) for k, v in (env_extra or {}).items()})
    handle = (ROOT / "logs" / f"{name}.out.log").open("a", encoding="utf-8", errors="replace")
    error = (ROOT / "logs" / f"{name}.err.log").open("a", encoding="utf-8", errors="replace")
    subprocess.Popen(
        [PY] + args, cwd=str(ROOT), env=environment,
        stdout=handle, stderr=error,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def arm_ports():
    for port, _env in ARM_SERVICES:
        try:
            ports = request(f"http://127.0.0.1:{port}/api/ports", timeout=6).get("ports") or []
            candidates = [p for p in ports if int(p.get("pid") or -1) == ARM_PID and p.get("device")]
            if candidates:
                return [p["device"] for p in sorted(candidates, key=lambda p: int("".join(ch for ch in p["device"] if ch.isdigit()) or 0))]
        except Exception:
            continue
    return []


def connect_arm(port, device, restore_drive):
    with _connect_lock:
        try:
            request(f"http://127.0.0.1:{port}/api/device/connect",
                    {"port": device, "baudrate": 115200, "protocol": "micropython"}, timeout=60)
            log(f"arm{port} connected to {device}")
            if restore_drive:
                try:
                    request(f"http://127.0.0.1:{port}/api/drive/enable", {}, timeout=20)
                    log(f"arm{port} drive re-enabled (was on before the restart)")
                except Exception as exc:
                    log(f"arm{port} drive restore failed: {exc}")
        except Exception as exc:
            log(f"arm{port} connect to {device} failed: {exc}")


def ensure_arm_services(processes):
    for index, (port, env_extra) in enumerate(ARM_SERVICES):
        if health(port):
            current = state(port)
            connection = current.get("connection") or {}
            safety = current.get("safety") or {}
            _last_drive[port] = bool(safety.get("driveEnabled"))
            if not (connection.get("open") and connection.get("port")):
                auto = {}
                try:
                    auto = request(f"http://127.0.0.1:{port}/api/auto/status", timeout=4)
                except Exception:
                    pass
                if auto.get("state") in ("running", "searching", "grasping", "detecting", "homing", "verifying"):
                    continue
                devices = arm_ports()
                if index < len(devices) and port not in _connecting:
                    _connecting.add(port)

                    def worker(p=port, device=devices[index], restore=_last_drive.get(port, False)):
                        try:
                            connect_arm(p, device, restore)
                        finally:
                            _connecting.discard(p)

                    threading.Thread(target=worker, name=f"connect-{port}", daemon=True).start()
                    log(f"arm{port} link closed; attaching {devices[index]}")
                elif index >= len(devices):
                    log(f"arm{port} link closed and no CH340K board found")
            continue

        # Service is down: restart it with the same environment as autostart.
        if time.time() - _last_restart.get(port, 0.0) < RESTART_COOLDOWN:
            continue  # give the previous restart time to boot
        _last_restart[port] = time.time()
        environment = {"AXIS_NO_AUTO_CONNECT": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        environment.update(env_extra)
        spawn(f"arm{index + 1}",
              ["-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", str(port)],
              environment)
        log(f"arm{port} service was down; restarted")


def camera_status(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/snapshot", timeout=3) as response:
            data = response.read()
        return 200 if len(data) > 1000 and data[:2] == b"\xff\xd8" else 503
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


def port_of(command, flag):
    if flag not in command:
        return None
    try:
        return int(command.split(flag, 1)[1].split()[0])
    except Exception:
        return None


def is_launcher(command: str) -> bool:
    """True for the .venv launcher row of a bridge (the child row is the same
    logical process)."""
    exe = command.strip().split(" ", 1)[0].strip('"').lower()
    return ".venv" in exe


def present_serials():
    try:
        from serial.tools import list_ports
        return {(info.serial_number or "").upper() for info in list_ports.comports()}
    except Exception:
        return set()


def ensure_cameras(processes, fails):
    serials = present_serials()
    known = {port for port, _serial in CAM_STREAMS}
    for pid, command in processes:
        if "openmv_usb_mjpeg" in command:
            if "--serial" not in command:
                # Legacy launch by COM number: it cannot survive a replug and
                # the serial-pinned bridge for the same port then competes with
                # it for the USB device -- the picture flickers or freezes.
                log(f"removing legacy camera bridge pid {pid}")
                kill(pid)
                continue
            port = port_of(command, "--http-port")
            if port not in known:
                log(f"removing stray camera bridge pid {pid} port={port}")
                kill(pid)

    for port, serial in CAM_STREAMS:
        status = camera_status(port)
        present = serial.upper() in serials
        # One bridge shows up as TWO python rows: the .venv launcher and the
        # interpreter it starts.  Only count launcher rows as copies, otherwise
        # the supervisor would "deduplicate" the pair and kill its own camera.
        rows = [(pid, command) for pid, command in processes
                if "openmv_usb_mjpeg" in command and port_of(command, "--http-port") == port]
        mine = [pid for pid, command in rows if is_launcher(command)]
        if status == 200:
            if len(mine) > 1:
                for pid in sorted(mine)[:-1]:
                    log(f"killing duplicate camera bridge pid {pid} port={port}")
                    kill(pid)
            fails[port] = 0
            continue
        if not mine:
            spawn(f"cam{1 if port == CAM_STREAMS[0][0] else 2}",
                  ["-u", "scripts/openmv_usb_mjpeg.py", "--serial", serial, "--http-port", str(port)])
            log(f"camera bridge {port} started for {serial}")
            fails[port] = 0
            continue
        if not present:
            fails[port] = 0
            continue
        fails[port] += 1
        log(f"camera {port} no frame although {serial} is present ({fails[port]}/{CAM_FAILS_TO_RESTART})")
        if fails[port] < CAM_FAILS_TO_RESTART:
            continue
        for pid, _command in rows:
            kill(pid)
        time.sleep(1.0)
        spawn(f"cam{1 if port == CAM_STREAMS[0][0] else 2}",
              ["-u", "scripts/openmv_usb_mjpeg.py", "--serial", serial, "--http-port", str(port)])
        log(f"camera bridge {port} restarted")
        fails[port] = 0


def ensure_voice_bridge(processes):
    if not (ROOT / ".xiaozhi_mcp_url").exists():
        return
    # One logical launch shows up as two python.exe rows here: the venv
    # launcher and the interpreter it starts.  Do NOT "deduplicate" them by
    # killing the newer PID -- that kills the worker and recreates the loop.
    # The bridge's own named mutex makes a genuinely duplicate copy exit before
    # it imports numpy/PIL.
    if any("xiaozhi_arm_bridge" in command for _pid, command in processes):
        return
    if time.time() - _last_restart.get("voice", 0.0) < _VOICE_RESTART_COOLDOWN:
        return
    _last_restart["voice"] = time.time()
    spawn("xiaozhi", ["-u", "scripts/xiaozhi_arm_bridge.py"])
    log("voice bridge was down; restarted")


def main() -> None:
    if not acquire_single_instance("Local\\AXIS_A6_Supervisor"):
        log("another system supervisor is already running; exiting")
        return
    log("system supervisor started")
    fails = {port: 0 for port, _serial in CAM_STREAMS}
    while True:
        processes = python_processes()
        ensure_arm_services(processes)
        ensure_cameras(processes, fails)
        ensure_voice_bridge(processes)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
