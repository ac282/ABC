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


# Send read-position queries for bus IDs 0..6 and print the raw reply.
code = (
    "import factory.z_main as Z, time; "
    "[(Z.uart.uart2.write(('#%03dPRAD!' % i).encode()), time.sleep(0.12)) for i in range(7)]; "
    "time.sleep(0.35); "
    "print('BUS_SCAN', Z.uart.uart2.read())"
)
print("SEND", post("/api/console", {"command": code}))
time.sleep(1.5)
logs = json.load(urllib.request.urlopen(BASE + "/api/logs?limit=30"))["logs"]
for entry in logs[-8:]:
    print(entry["time"], entry["level"], entry["source"], entry["message"][:300])
