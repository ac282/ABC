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
time.sleep(0.7)
print("ENABLE", post("/api/drive/enable"))
time.sleep(0.3)
print("CLOSE", post("/api/gripper", {"action": "close"})["gripper"])
time.sleep(1.4)
print("OPEN", post("/api/gripper", {"action": "open"})["gripper"])
time.sleep(0.8)
s = get("/api/state")
print("STATE", s["mode"], s["connection"]["protocol"], s["safety"]["driveEnabled"], s["gripper"])
logs = get("/api/logs?limit=160")["logs"]
for x in logs[-24:]:
    print(x["id"], x["time"], x["level"], x["source"], x["message"][:180])
