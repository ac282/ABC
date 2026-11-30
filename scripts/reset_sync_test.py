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


print("SEND_RESET", post("/api/console", {"command": "import machine; machine.reset()"}))
time.sleep(8)
s = get("/api/state")
print("STATE", s["mode"], s["connection"]["protocol"], s["safety"]["driveEnabled"])
print("JOINTS", [round(v, 2) for v in s["joints"]], "BUS", s["busServos"]["pulses"], "GRIP", s["gripper"])
print("LAST_RESET", s["device"].get("lastResetAt"))
logs = get("/api/logs?limit=160")["logs"]
for x in logs[-32:]:
    print(x["id"], x["time"], x["level"], x["source"], x["message"][:180])
