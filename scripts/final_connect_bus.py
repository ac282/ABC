import json
import time
import urllib.request

BASE = "http://127.0.0.1:8765"


def get(path):
    return json.load(urllib.request.urlopen(BASE + path))


def post(path, body=None):
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    return json.load(urllib.request.urlopen(req))


print("HEALTH", get("/api/health"))
print("CONNECT", post("/api/device/connect", {"port": "COM10", "baudrate": 115200, "protocol": "micropython"}))
time.sleep(0.5)
print("ENABLE", post("/api/drive/enable"))
time.sleep(0.3)
s = get("/api/state")
print("PROTOCOL", s["connection"]["protocol"], s["connection"]["protocolLabel"])
print("DRIVE", s["safety"]["driveEnabled"], "BUS", s["busServos"], "GRIP", s["gripper"])
