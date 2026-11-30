import json
import time
import urllib.request

BASE = "http://127.0.0.1:8765"


def get(path):
    return json.load(urllib.request.urlopen(BASE + path))


def post(path, body):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return json.load(urllib.request.urlopen(req))


def console(code):
    try:
        post("/api/console", {"command": code})
        print("SENT", code)
    except Exception as exc:
        print("ERR", exc)
    time.sleep(1.5)


state = get("/api/state")
print("MODE", state["mode"], state["connection"]["protocol"], "drive", state["safety"]["driveEnabled"])
console("import factory.z_main as Z; Z.parse_action('#005P1700T1200!'); print('AXIS_BUS_GRIP 1700')")
time.sleep(1.0)
console("import factory.z_main as Z; Z.parse_action('#005P1200T1200!'); print('AXIS_BUS_GRIP 1200')")
logs = get("/api/logs?limit=200")["logs"]
for entry in logs[-30:]:
    print(entry["id"], entry["time"], entry["level"], entry["source"], entry["message"][:180])
