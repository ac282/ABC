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


print("CONNECT", post("/api/device/connect", {"port": "COM10", "baudrate": 115200, "protocol": "micropython"}))
time.sleep(0.6)
print("ENABLE", post("/api/drive/enable"))
time.sleep(0.3)
s = get("/api/state")
print("AFTER_CONNECT joints", [round(v, 2) for v in s["joints"]], "targets", [round(v, 2) for v in s["targets"]])
print("S1 1580", post("/api/servo", {"channel": 1, "pulse": 1580, "timeMs": 500})["joints"][0])
time.sleep(0.5)
print("S1 1500", post("/api/servo", {"channel": 1, "pulse": 1500, "timeMs": 500})["joints"][0])
print("S4 1560 -> J5", post("/api/servo", {"channel": 4, "pulse": 1560, "timeMs": 400})["joints"][4])
print("S5 1560 -> J4", post("/api/servo", {"channel": 5, "pulse": 1560, "timeMs": 400})["joints"][3])
print("S4 1500", post("/api/servo", {"channel": 4, "pulse": 1500, "timeMs": 400})["joints"][4])
print("S5 1500", post("/api/servo", {"channel": 5, "pulse": 1500, "timeMs": 400})["joints"][3])
s = get("/api/state")
print("FINAL joints", [round(v, 2) for v in s["joints"]], "bus", s["busServos"]["pulses"])
logs = get("/api/logs?limit=80")["logs"]
for x in logs[-15:]:
    print(x["id"], x["time"], x["level"], x["source"], x["message"][:160])
