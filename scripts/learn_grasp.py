"""Train the grasp logic: run supervised picks and let the learner tune.

Every attempt is scored by the picker itself (did the block leave the table?).
Two failures in a row revert to the last known-good knobs and perturb one of
them, so the success rate climbs instead of drifting.

Usage:  python scripts/learn_grasp.py [arm] [rounds] [color]
        arm    1 (left, 8765) or 2 (right, 8766)
        rounds default 5
        color  auto (default) or red/green/blue/yellow
"""
import json
import sys
import time
import urllib.request

ARM = int(sys.argv[1]) if len(sys.argv) > 1 else 1
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
COLOUR = sys.argv[3] if len(sys.argv) > 3 else "auto"
BASE = f"http://127.0.0.1:{8765 if ARM == 1 else 8766}"
LIMIT = 240.0


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as response:
        return json.load(response)


def post(path, payload):
    request = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def learned():
    try:
        return get("/api/auto/learn")
    except Exception:
        return {}


def run_round(index: int) -> str:
    print(f"=== round {index}/{ROUNDS} ===", flush=True)
    started = post("/api/auto/start", {"color": COLOUR})
    if started.get("state") == "error":
        print("  start failed:", started.get("message"), flush=True)
        return "error"
    t0 = time.time()
    last = None
    outcome = "timeout"
    while time.time() - t0 < LIMIT:
        status = get("/api/auto/status")
        key = (status.get("state"), status.get("message"))
        if key != last:
            print(f"  {time.time() - t0:6.1f}s  {status.get('state')}: {status.get('message')}", flush=True)
            last = key
        if status.get("state") == "done":
            outcome = "win"
            break
        if status.get("state") in ("error", "idle"):
            outcome = "fail"
            break
        time.sleep(0.5)
    info = learned()
    print(f"  -> {outcome}  ·  learned hands {info.get('wins')}/{info.get('attempts')} "
          f"({info.get('rate')}%)  backoff {info.get('backoff_us')} us  "
          f"aim {info.get('jaw_dx'):+.3f},{info.get('jaw_dy'):+.3f}", flush=True)
    return outcome


results = [run_round(i + 1) for i in range(ROUNDS)]
wins = results.count("win")
info = learned()
print(f"SUMMARY {results}", flush=True)
print(f"SUCCESS {wins}/{len(results)} ({round(100.0 * wins / max(1, len(results)), 1)}%)", flush=True)
print(f"LEARNED {json.dumps(info, ensure_ascii=False)}", flush=True)
