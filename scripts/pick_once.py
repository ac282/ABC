"""Run one supervised pick and print every phase with its timestamp.

Usage:  python scripts/pick_once.py [arm] [color] [seconds]
        arm   1 (default) or 2
        color red|green|blue|yellow|auto (default auto)
"""
import json
import sys
import time
import urllib.request

ARM = int(sys.argv[1]) if len(sys.argv) > 1 else 1
COLOUR = sys.argv[2] if len(sys.argv) > 2 else "auto"
LIMIT = float(sys.argv[3]) if len(sys.argv) > 3 else 180
BASE = "http://127.0.0.1:8765" if ARM == 1 else "http://127.0.0.1:8766"


def post(path, payload):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


print("arm", ARM, "pick", COLOUR, "->", post("/api/auto/start", {"color": COLOUR}).get("state"), flush=True)
t0 = time.time()
last = None
while time.time() - t0 < LIMIT:
    st = json.load(urllib.request.urlopen(BASE + "/api/auto/status", timeout=6))
    key = (st.get("state"), st.get("message"))
    if key != last:
        print(f"{time.time() - t0:6.1f}s  {st.get('state')}: {st.get('message')}", flush=True)
        last = key
    if st.get("state") in ("done", "error", "idle"):
        break
    time.sleep(0.5)
print("TOTAL", round(time.time() - t0, 1), "s ->",
      json.load(urllib.request.urlopen(BASE + "/api/auto/status", timeout=6)).get("state"), flush=True)
