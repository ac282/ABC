"""Camera watchdog: restarts a stalled OpenMV MJPEG stream.

Every INTERVAL seconds it fetches one frame from each stream.  After FAILS
consecutive failures it kills the stream process for that port, resets the
board (if mpremote can reach it) and relaunches the stream.
"""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LOG = ROOT / "logs" / "camera_watchdog.log"
STREAMS = [(8101, "COM19"), (8102, "COM20")]
INTERVAL = 15
FAILS = 3

fail_count = {port: 0 for port, _ in STREAMS}


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def frame_ok(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/snapshot", timeout=6) as resp:
            data = resp.read()
        return len(data) > 2000
    except Exception:
        return False


def kill_stream(port: int) -> None:
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*http-port {port}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30)


def reset_board(port_name: str) -> None:
    try:
        subprocess.run(
            [PY, "-m", "mpremote", "connect", port_name, "exec", "import machine; machine.reset()"],
            cwd=str(ROOT), capture_output=True, timeout=25,
        )
    except Exception:
        pass


def start_stream(port: int, com: str) -> None:
    subprocess.Popen(
        [PY, "-u", "scripts/openmv_usb_mjpeg.py", "--port", com, "--http-port", str(port)],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def main() -> None:
    log("watchdog started")
    while True:
        for port, com in STREAMS:
            if frame_ok(port):
                fail_count[port] = 0
                continue
            fail_count[port] += 1
            log(f"port {port} no frame ({fail_count[port]}/{FAILS})")
            if fail_count[port] >= FAILS:
                log(f"restarting stream {port} on {com}")
                kill_stream(port)
                time.sleep(2)
                reset_board(com)
                time.sleep(3)
                start_stream(port, com)
                fail_count[port] = 0
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
