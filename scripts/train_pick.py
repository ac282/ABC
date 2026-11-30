"""Run repeatable pick trials and report the success rate.

The picker learns the camera-to-jaw point from every successful grasp
(data/jaw_point.json), so repeated supervised trials are the "training" this
project supports.  Each round:

  1. park the arm at the observation pose for the current table,
  2. pick whichever colour block is best visible,
  3. run one auto-pick and record done / error / timeout.

Usage:  python scripts/train_pick.py [rounds] [min_area]
"""
import io
import json
import sys
import time
import urllib.request

sys.path.insert(0, ".")
from server.vision import detect_color

BASE = "http://127.0.0.1:8765"
CAM = "http://127.0.0.1:8101/snapshot"
OBS_BASE = 1700
# The table moves between sessions, so a round first looks for the blocks at the
# known observation angle and then pans the base until something is in view.
BASE_CANDIDATES = [1700, 1600, 1800, 1500, 1400, 1900]
POSE = {1: OBS_BASE, 2: 1500, 3: 1980, 4: 730, 5: 1500, 6: 1150}
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
MIN_AREA = float(sys.argv[2]) if len(sys.argv) > 2 else 6000
ROUND_TIMEOUT = 180


def post(path, payload=None, timeout=40):
    data = json.dumps(payload if payload is not None else {}).encode()
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def get(path, timeout=10):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as response:
        return json.load(response)


def set_pose(base=None):
    pose = dict(POSE)
    pose[1] = int(base if base is not None else OBS_BASE)
    post("/api/servos", {"servos": [{"channel": c, "pulse": p} for c, p in pose.items()], "timeMs": 1400})
    time.sleep(2.2)


def visible_colours():
    with urllib.request.urlopen(f"{CAM}?t={int(time.time()*1000)}", timeout=6) as response:
        frame = response.read()
    hits = {}
    for colour in ("red", "green", "blue", "yellow"):
        det = detect_color(frame, colour)
        area = det.get("area") or 0
        if det.get("found") and area >= MIN_AREA and det.get("border", 0) < 3:
            hits[colour] = area
    return hits


def run_pick(colour):
    post("/api/auto/start", {"color": colour})
    deadline = time.time() + ROUND_TIMEOUT
    last = None
    while time.time() < deadline:
        status = get("/api/auto/status")
        state = status.get("state")
        message = status.get("message") or ""
        if (state, message) != last:
            print(f"  {time.strftime('%H:%M:%S')} {state}: {message}", flush=True)
            last = (state, message)
        if state in ("done", "error"):
            return state, message
        time.sleep(2.0)
    try:
        post("/api/auto/stop")
    except Exception:
        pass
    return "timeout", "round exceeded"


def main():
    print(f"training on {BASE}, {ROUNDS} rounds, observation base {OBS_BASE}", flush=True)
    results = []
    used = {}
    for index in range(1, ROUNDS + 1):
        print(f"=== round {index}/{ROUNDS} ===", flush=True)
        base = None
        colours = {}
        for candidate in BASE_CANDIDATES:
            set_pose(candidate)
            colours = visible_colours()
            if colours:
                base = candidate
                print(f"  blocks visible at base {candidate}", flush=True)
                break
        if not colours:
            print("  no block visible anywhere in the sweep; skipping", flush=True)
            results.append(("none", "skipped", ""))
            continue
        round_started = time.time()
        # Rotate colours: always taking the largest blob would train yellow only,
        # and every colour has its own grasp angle.  Least-used wins, area breaks ties.
        colour = min(colours, key=lambda name: (used.get(name, 0), -colours[name]))
        used[colour] = used.get(colour, 0) + 1
        print(f"  target colour {colour} (area {colours[colour]:.0f})", flush=True)
        state, message = run_pick(colour)
        print(f"  result: {state} - {message}", flush=True)
        results.append((colour, state, message))
        print(f"  round wall time {round(time.time() - round_started, 1)} s", flush=True)
        time.sleep(1.0)
    done = sum(1 for _c, s, _m in results if s == "done")
    picked = sum(1 for c, _s, _m in results if c != "none")
    print("SUMMARY", json.dumps(results, ensure_ascii=False), flush=True)
    if picked:
        print(f"SUCCESS {done}/{picked} ({done / picked * 100:.0f}%)", flush=True)


if __name__ == "__main__":
    main()
