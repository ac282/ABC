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


print("DISCONNECT", post("/api/device/disconnect"))
time.sleep(0.5)
print("CONNECT", post("/api/device/connect", {"port": "COM11", "baudrate": 115200, "protocol": "micropython"}))
time.sleep(0.6)
print("ENABLE", post("/api/drive/enable"))
time.sleep(0.3)
s = get("/api/state")
print("STATE", s["mode"], s["connection"]["port"], s["connection"]["protocol"], s["connection"]["open"], "drive", s["safety"]["driveEnabled"])
print("BUS", s["busServos"])
logs = get("/api/logs?limit=30")["logs"]
for x in logs[-10:]:
    print(x["time"], x["level"], x["source"], x["message"][:150])
