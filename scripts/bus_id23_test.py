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


def console(code, wait=1.6):
    print("SEND", code)
    post("/api/console", {"command": code})
    time.sleep(wait)
    logs = json.load(urllib.request.urlopen(BASE + "/api/logs?limit=12"))["logs"]
    for entry in logs[-4:]:
        print(entry["time"], entry["level"], entry["message"][:160])


for bus_id in (2, 3, 4):
    code = (
        "import factory.z_main as Z, time; "
        f"Z.parse_action('#{bus_id:03d}PON!'); time.sleep(0.2); "
        f"Z.parse_action('#{bus_id:03d}P1600T1000!'); time.sleep(1.2); "
        f"Z.uart.uart2.write(b'#{bus_id:03d}PRAD!'); time.sleep(0.25); "
        f"print('ID{bus_id}_POS', Z.uart.uart2.read())"
    )
    console(code, 2.0)
    code_back = (
        "import factory.z_main as Z, time; "
        f"Z.parse_action('#{bus_id:03d}P1500T1000!'); time.sleep(1.0)"
    )
    console(code_back, 1.4)
