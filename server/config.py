"""Configuration and small JSON persistence helpers."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
WEB_DIST = ROOT / "web" / "dist"
SETTINGS_PATH = DATA_DIR / "settings.json"
PROGRAMS_PATH = DATA_DIR / "programs.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "device": {
        "port": "auto",
        "baudrate": 115200,
        "protocol": "monitor",
        "autoConnect": True,
        "monitorOnly": True,
    },
    "motion": {
        "speedOverride": 42,
        "homeJoints": [0.0, -30.0, 70.0, 0.0, 48.0, 0.0],
        "parkJoints": [28.0, -42.0, 84.0, 0.0, 38.0, 0.0],
        "readyJoints": [30.0, -5.0, 60.0, 25.0, 70.0, 0.0],
    },
    "customProtocol": {
        "label": "自定义 ASCII",
        "move": "MOVJ {j1} {j2} {j3} {j4} {j5} {j6} V{speed}",
        "enable": "SERVO ON",
        "disable": "SERVO OFF",
        "stop": "STOP",
        "home": "HOME",
        "gripper": "GRIP {value}",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class SettingsStore:
    def __init__(self, path: Path = SETTINGS_PATH):
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_SETTINGS)
        self.reload()

    def reload(self) -> dict:
        with self._lock:
            if self.path.exists():
                try:
                    loaded = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        self._data = _deep_merge(DEFAULT_SETTINGS, loaded)
                except (OSError, json.JSONDecodeError):
                    pass
            return self._data

    def get(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def save(self, patch: dict | None = None) -> dict:
        with self._lock:
            if patch:
                self._data = _deep_merge(self._data, patch)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
            return copy.deepcopy(self._data)


settings = SettingsStore()


class ProgramStore:
    def __init__(self, path: Path = PROGRAMS_PATH):
        self.path = path
        self._lock = threading.RLock()
        self._programs: list[dict] = []
        self._load_or_seed()

    def _load_or_seed(self) -> None:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and isinstance(payload.get("programs"), list):
                    self._programs = payload["programs"]
                    return
            except (OSError, json.JSONDecodeError):
                pass
        self._programs = [
            {
                "id": "demo-pick-place",
                "name": "拾放演示",
                "description": "示例轨迹：观察位 → 接近取件 → 抓取 → 提升 → 放置 → 归位。合成数据，仅用于演示数字孪生轨迹；不代表真实工件坐标。",
                "sample": True,
                "createdAt": "2026-11-17T10:00:00+08:00",
                "updatedAt": "2026-11-17T15:20:00+08:00",
                "steps": [
                    {"id": "s1", "name": "待机观察", "joints": [90, -35.37, 113.02, 0, 42.35, -90], "speed": 38, "dwell": 0.5, "enabled": True},
                    {"id": "s2", "name": "接近取件位", "joints": [27.62, 7.65, 72.02, 30.89, 93.23, -146], "speed": 28, "dwell": 0.4, "enabled": True},
                    {"id": "s3", "name": "抓取位", "joints": [32.92, 25.07, 74.24, 8.1, 93.33, -147.5], "speed": 16, "dwell": 0.7, "enabled": True},
                    {"id": "s4", "name": "提升", "joints": [22.96, 14.95, 77.73, 33.23, 88.4, -154.27], "speed": 22, "dwell": 0.4, "enabled": True},
                    {"id": "s5", "name": "转移放置", "joints": [-46.6, 9.15, 102.94, -31.52, 100.62, -223.24], "speed": 26, "dwell": 0.7, "enabled": True},
                    {"id": "s6", "name": "归位观察", "joints": [90, -35.37, 113.02, 0, 42.35, -90], "speed": 38, "dwell": 0.3, "enabled": True},
                ],
            }
        ]
        self.save()

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            payload = {"programs": self._programs}
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def list(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self._programs)

    def get(self, program_id: str) -> dict | None:
        with self._lock:
            for program in self._programs:
                if program.get("id") == program_id:
                    return copy.deepcopy(program)
        return None

    def upsert(self, program: dict) -> dict:
        with self._lock:
            now = program.get("updatedAt") or datetime_now()
            program = copy.deepcopy(program)
            program["updatedAt"] = now
            for index, existing in enumerate(self._programs):
                if existing.get("id") == program.get("id"):
                    program.setdefault("createdAt", existing.get("createdAt", now))
                    self._programs[index] = program
                    self.save()
                    return copy.deepcopy(program)
            program.setdefault("createdAt", now)
            self._programs.append(program)
            self.save()
            return copy.deepcopy(program)

    def delete(self, program_id: str) -> bool:
        with self._lock:
            before = len(self._programs)
            self._programs = [p for p in self._programs if p.get("id") != program_id]
            if len(self._programs) != before:
                self.save()
                return True
            return False


def datetime_now() -> str:
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


programs = ProgramStore()
