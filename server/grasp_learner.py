"""Outcome-driven tuning of the grasp parameters ("训练").

Every grasp attempt records what the picker used and what happened.  The rules
form a small hill-climb with a guaranteed fallback to the last configuration
that actually worked:

  * success       -> lock the current knobs in as "last good"
  * 2 failures    -> revert to the last good set, then perturb ONE knob
                     (depth backoff, aim point x or y) and try again

This is deliberately not a neural net: with only a few tries per session an
explainable hill-climb converges, and it can never drift far from a known-good
grasp -- which is what "保证可以正常抓取" needs.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

PARAMS_FILE = "grasp_learned.json"
LOG_FILE = "grasp_log.jsonl"

BACKOFF_MIN = -40
BACKOFF_MAX = 120

DEFAULTS = {
    "backoff_us": 0,
    "jaw_dx": 0.0,
    "jaw_dy": 0.0,
    "last_good": None,
    "fails_since_good": 0,
    "attempts": 0,
    "wins": 0,
    "history": [],
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def load(data_dir: Path) -> dict:
    path = Path(data_dir) / PARAMS_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        raw = {}
    params = dict(DEFAULTS)
    params.update(raw if isinstance(raw, dict) else {})
    return params


def save(data_dir: Path, params: dict) -> None:
    try:
        path = Path(data_dir) / PARAMS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(params, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def observe(data_dir: Path, outcome: str, features: dict | None = None) -> dict:
    """Fold one attempt into the parameters and return the new set."""
    params = load(data_dir)
    params["attempts"] = int(params.get("attempts", 0)) + 1
    if outcome == "win":
        params["wins"] = int(params.get("wins", 0)) + 1
    history = list(params.get("history") or [])
    history.append(outcome)
    params["history"] = history[-60:]

    current = {
        "backoff_us": int(params.get("backoff_us", 0)),
        "jaw_dx": float(params.get("jaw_dx", 0.0)),
        "jaw_dy": float(params.get("jaw_dy", 0.0)),
    }
    if outcome == "win":
        params["last_good"] = current
        params["fails_since_good"] = 0
    else:
        params["fails_since_good"] = int(params.get("fails_since_good", 0)) + 1
        if params["fails_since_good"] >= 2:
            base = params.get("last_good") or {"backoff_us": 0, "jaw_dx": 0.0, "jaw_dy": 0.0}
            params["backoff_us"] = int(base.get("backoff_us", 0))
            params["jaw_dx"] = float(base.get("jaw_dx", 0.0))
            params["jaw_dy"] = float(base.get("jaw_dy", 0.0))
            knob = random.choice(("backoff_us", "jaw_dx", "jaw_dy"))
            if knob == "backoff_us":
                # "still" (block untouched, jaws closed on air) is what this
                # rig shows when the jaws stop ABOVE/BEHIND the cube -- the
                # operator's fix is to dive deeper, i.e. a smaller backoff.
                # "moved" means the first attempt shoved the cube: pull back.
                step = -10 if outcome == "still" else 10
                params["backoff_us"] = int(_clamp(params["backoff_us"] + step, BACKOFF_MIN, BACKOFF_MAX))
            elif knob == "jaw_dx":
                params["jaw_dx"] = round(_clamp(params["jaw_dx"] + random.choice((-0.02, 0.02)), -0.15, 0.15), 4)
            else:
                params["jaw_dy"] = round(_clamp(params["jaw_dy"] + random.choice((-0.02, 0.02)), -0.15, 0.15), 4)
            params["fails_since_good"] = 0

    save(data_dir, params)
    try:
        record = {"outcome": outcome, "at": __import__("time").time(),
                  "backoff_us": params["backoff_us"],
                  "jaw_dx": params["jaw_dx"], "jaw_dy": params["jaw_dy"],
                  "attempts": params["attempts"], "wins": params["wins"]}
        if features:
            record["features"] = features
        with open(Path(data_dir) / LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return params


def success_rate(params: dict, window: int = 20) -> float:
    history = list(params.get("history") or [])[-window:]
    if not history:
        return 0.0
    return round(100.0 * history.count("win") / len(history), 1)


def reset(data_dir: Path) -> dict:
    params = dict(DEFAULTS)
    params["last_good"] = None
    params["history"] = []
    save(data_dir, params)
    return params
