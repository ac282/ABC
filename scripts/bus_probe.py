import json
import time
import urllib.request

BASE = "http://127.0.0.1:8765"


def post(path, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    return json.load(urllib.request.urlopen(req))


code = (
    "import factory.z_main as Z, time; "
    "Z.uart.uart2.write(b'#005PRAD!'); "
    "time.sleep(0.25); "
    "print('BUS_RX', Z.uart.uart2.read())"
)
print("SEND", post("/api/console", {"command": code}))
time.sleep(1.2)
logs = json.load(urllib.request.urlopen(BASE + "/api/logs?limit=30"))["logs"]
for entry in logs[-12:]:
    print(entry["time"], entry["level"], entry["source"], entry["message"][:200])
