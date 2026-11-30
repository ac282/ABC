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
print("S1 1580", post("/api/servo", {"channel": 1, "pulse": 1580, "timeMs": 600})["busServos"])
time.sleep(1.2)
print("S1 1500", post("/api/servo", {"channel": 1, "pulse": 1500, "timeMs": 600})["busServos"])
time.sleep(0.7)
s = get("/api/state")
print("STATE", s["mode"], s["connection"]["protocol"], s["safety"]["driveEnabled"])
print("BUS", s["busServos"], "GRIP", s["gripper"])
logs = get("/api/logs?limit=120")["logs"]
for x in logs[-18:]:
    print(x["id"], x["time"], x["level"], x["source"], x["message"][:180])
