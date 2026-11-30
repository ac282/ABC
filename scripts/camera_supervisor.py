"""DEPRECATED: use scripts/system_supervisor.py (it also covers arms + voice bridge).

Keep the two OpenMV camera streams alive across USB unplug / replug.

The cameras are identified by their USB serial numbers, so Windows renumbering
COM3 -> COM12 does not matter.  For every stream the supervisor guarantees:

  * exactly one bridge process per HTTP port,
  * a bridge keeps running (and listening on its port) while the camera is away,
  * a bridge that stops streaming while its camera IS present is restarted,
  * stray bridges on unknown ports are removed.

It only acts after the stream has failed for FAILS_TO_RESTART cycles, so a
momentary hiccup does not tear the link down.  Run it once; it loops forever.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LOG = ROOT / "logs" / "camera_supervisor.log"

# (http port, camera USB serial).  8101 = left arm camera, 8102 = right arm.
STREAMS = [
    (8101, os.environ.get("AXIS_CAM1_SERIAL", "3180345E3532")),
    (8102, os.environ.get("AXIS_CAM2_SERIAL", "315E34473532")),
]
INTERVAL = 8.0
FAILS_TO_RESTART = 2

_PS_QUERY = (
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
    "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
)


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + message + "\n")


def present_serials() -> set:
    try:
        from serial.tools import list_ports
        return {(info.serial_number or "").upper() for info in list_ports.comports()}
    except Exception:
        return set()


def bridge_processes() -> list:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_QUERY],
            capture_output=True, text=True, timeout=25,
        )
        output = (result.stdout or "").strip()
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
    found = []
    for item in data:
        command = item.get("CommandLine") or ""
        if "openmv_usb_mjpeg" in command:
            found.append((int(item.get("ProcessId")), command))
    return found


def port_of(command: str):
    if "--http-port" not in command:
        return None
    try:
        return int(command.split("--http-port", 1)[1].split()[0])
    except Exception:
        return None


def kill(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, timeout=15)
    except Exception:
        pass


def start_bridge(port: int, serial: str) -> None:
    index = 1 if port == STREAMS[0][0] else 2
    log_path = ROOT / "logs" / f"cam{index}.log"
    handle = log_path.open("a", encoding="utf-8", errors="replace")
    subprocess.Popen(
        [PY, "-u", "scripts/openmv_usb_mjpeg.py", "--serial", serial, "--http-port", str(port)],
        cwd=str(ROOT), stdout=handle, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    log(f"started bridge on {port} for camera {serial}")


def http_status(port: int):
    """200 = frames flowing, 503 = listening but no frame, None = not listening."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/snapshot", timeout=3) as response:
            return 200 if len(response.read()) > 1000 else 503
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


def main() -> None:
    log("supervisor started")
    fails = {port: 0 for port, _ in STREAMS}
    while True:
        serials = present_serials()
        processes = bridge_processes()
        known = {port for port, _ in STREAMS}

        keep = []
        for pid, command in processes:
            port = port_of(command)
            if port in known:
                keep.append((pid, command))
            else:
                log(f"removing stray bridge pid {pid} port={port}")
                kill(pid)
        processes = keep

        for port, serial in STREAMS:
            mine = [(pid, command) for pid, command in processes if port_of(command) == port]
            status = http_status(port)
            present = serial.upper() in serials

            if status == 200:
                if fails[port]:
                    log(f"{port} streaming again")
                fails[port] = 0
                # NOTE: one bridge shows up as two pids (the venv launcher plus
                # the runtime it spawns), so the count is not a duplicate check.
                continue

            # No bridge at all for this port: start one, camera present or not.
            if not mine:
                start_bridge(port, serial)
                fails[port] = 0
                continue

            if not present:
                fails[port] = 0
                continue

            fails[port] += 1
            log(f"{port} no frame although camera {serial} is present "
                f"({fails[port]}/{FAILS_TO_RESTART})")
            if fails[port] < FAILS_TO_RESTART:
                continue
            for pid, _ in mine:
                kill(pid)
            time.sleep(1.0)
            start_bridge(port, serial)
            fails[port] = 0

        time.sleep(INTERVAL)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
