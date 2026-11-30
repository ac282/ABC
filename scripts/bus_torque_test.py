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


def console(code, wait=1.4):
    print("SEND", code)
    post("/api/console", {"command": code})
    time.sleep(wait)
    logs = json.load(urllib.request.urlopen(BASE + "/api/logs?limit=12"))["logs"]
    for entry in logs[-5:]:
        print(entry["time"], entry["level"], entry["message"][:180])


console(
    "import factory.z_main as Z, time; Z.parse_action('#001PON!'); time.sleep(0.3); "
    "Z.parse_action('#001P1600T1000!'); time.sleep(1.2); "
    "Z.uart.uart2.write(b'#001PRAD!'); time.sleep(0.25); "
    "print('ID1_AFTER_ON', Z.uart.uart2.read())",
    2.2,
)
console(
    "import factory.z_main as Z, time; Z.parse_action('#001P1500T1000!'); time.sleep(1.2); "
    "Z.uart.uart2.write(b'#001PRAD!'); time.sleep(0.25); "
    "print('ID1_BACK', Z.uart.uart2.read())",
    2.0,
)
