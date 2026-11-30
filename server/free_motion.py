"""Free joint motion for demonstration.

All joints oscillate independently with small amplitudes.  This is deliberately
slow and bounded: it is a visual "free joints" mode, not a random full-range
sweep that could hit the table or the camera.
"""
from __future__ import annotations

import math
import threading
import time


class FreeMotionService:
    def __init__(self, controller):
        self.controller = controller
        self._lock = threading.RLock()
        self._worker = None
        self._stop = threading.Event()
        self._state = "idle"
        self._message = "自由关节待机"

    def status(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "message": self._message,
                "hardware": bool(
                    getattr(self.controller, "mode", "") == "hardware"
                    and getattr(self.controller, "link_open", False)
                ),
            }

    def start(self) -> dict:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return self.status()
            self._stop.clear()
            self._state = "running"
            self._message = "自由关节运行中"
            self._worker = threading.Thread(target=self._run, name="free-joints", daemon=True)
            self._worker.start()
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        try:
            self.controller.stop_bus_servos()
        except Exception:
            pass
        with self._lock:
            self._state = "idle"
            self._message = "自由关节已停止"
        return self.status()

    def _run(self) -> None:
        # channel, amplitude(us), frequency(hz), phase
        motions = [
            (1, 100, 0.07, 0.0),
            (2, 75, 0.09, 1.3),
            (3, 110, 0.08, 2.1),
            (4, 110, 0.11, 0.7),
            (5, 110, 0.10, 2.8),
        ]
        start = time.monotonic()
        try:
            while not self._stop.is_set():
                elapsed = time.monotonic() - start
                items = []
                for channel, amplitude, frequency, phase in motions:
                    pulse = int(round(1500 + amplitude * math.sin(2 * math.pi * frequency * elapsed + phase)))
                    pulse = max(500, min(2500, pulse))
                    items.append({"channel": channel, "pulse": pulse})
                # Gentle gripper breathing, not a hard close.
                gripper = int(round(1450 + 180 * math.sin(2 * math.pi * 0.09 * elapsed)))
                items.append({"channel": 6, "pulse": max(1200, min(1700, gripper))})
                if self._stop.is_set():
                    break
                self.controller.set_bus_servos(items, 520)
                time.sleep(0.32)
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._message = f"自由关节异常：{exc}"
            return
        finally:
            try:
                if getattr(self.controller, "link_open", False):
                    self.controller.stop_bus_servos()
            except Exception:
                pass
        with self._lock:
            if self._state == "running":
                self._state = "idle"
                self._message = "自由关节已停止"
