"""Connect the two CH340K arm boards to the two arm services.

Windows renumbers CH340 ports after every replug, so a hard-coded COM14/COM15
fails silently.  This picks the arm boards by USB PID (0x7522 = CH340K; the
XiaoZhi voice module uses 0x7523) and assigns them in numeric port order:

    first CH340K  -> arm 1 (http://127.0.0.1:8765)
    second CH340K -> arm 2 (http://127.0.0.1:8766)

If the two arms happen to be wired the other way round, pin them explicitly:

    $env:AXIS_ARM1_PORT = "COM12"; $env:AXIS_ARM2_PORT = "COM9"
"""
import json
import os
import re
import sys
import time
import urllib.request

SERVICES = [("http://127.0.0.1:8765", "arm1"), ("http://127.0.0.1:8766", "arm2")]
ARM_PID = 0x7522


def request(url, payload=None, timeout=45):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def wait_service(base, seconds=40):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            request(base + "/api/health", timeout=3)
            return True
        except Exception:
            time.sleep(1.0)
    return False


def _port_number(name):
    digits = re.sub(r"\D", "", str(name))
    return int(digits) if digits else 0


def arm_ports(base):
    ports = request(base + "/api/ports", timeout=10).get("ports") or []
    arms = [p for p in ports if int(p.get("pid") or -1) == ARM_PID]
    # COM9 must sort before COM12 -- plain string order would swap the arms.
    return sorted((p.get("device") for p in arms if p.get("device")), key=_port_number)


def resolve_ports(found):
    pinned = [os.environ.get("AXIS_ARM1_PORT", "").strip(),
              os.environ.get("AXIS_ARM2_PORT", "").strip()]
    if all(pinned):
        return pinned
    return found


def wait_connection(base, port, seconds=15):
    """A connect is asynchronous: the REPL takeover runs in the background."""
    deadline = time.time() + seconds
    state = {}
    while time.time() < deadline:
        try:
            state = request(base + "/api/state", timeout=6)
            conn = state.get("connection") or {}
            if conn.get("open") and conn.get("port") == port:
                return conn
        except Exception:
            pass
        time.sleep(0.8)
    return (state.get("connection") or {})


def main() -> int:
    if not wait_service(SERVICES[0][0]):
        print("arm1 service not reachable")
        return 1
    devices = resolve_ports(arm_ports(SERVICES[0][0]))
    if not devices:
        print("no CH340K arm ports found")
        return 1
    print("arm ports:", ", ".join(devices))

    # Both services may be holding the port the other one needs (the arms got
    # swapped after a replug), so release everything before assigning again.
    states = {}
    for base, name in SERVICES:
        if not wait_service(base):
            print(name, "service not reachable")
            continue
        try:
            states[base] = request(base + "/api/state", timeout=10)
        except Exception as exc:
            print(name, "state failed:", exc)

    needs_change = any(
        ((states.get(base) or {}).get("connection") or {}).get("port") != devices[index]
        for index, (base, _name) in enumerate(SERVICES)
    )
    if needs_change:
        for base, _name in SERVICES:
            conn = (states.get(base) or {}).get("connection") or {}
            if conn.get("open"):
                try:
                    request(base + "/api/device/disconnect", {}, timeout=25)
                    time.sleep(1.5)
                except Exception:
                    pass

    for index, (base, name) in enumerate(SERVICES):
        if index >= len(devices):
            print(name, "no free arm port")
            continue
        if base not in states:
            continue
        port = devices[index]
        try:
            current = ((states.get(base) or {}).get("connection") or {})
            if not needs_change and current.get("open") and current.get("port") == port:
                print(name, "already on", port)
                continue
            request(base + "/api/device/connect",
                    {"port": port, "baudrate": 115200, "protocol": "micropython"},
                    timeout=60)
            conn = wait_connection(base, port)
            print(name, "->", conn.get("port"), "open=", conn.get("open"))
        except Exception as exc:
            print(name, "connect failed:", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
