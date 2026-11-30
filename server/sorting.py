"""Single-arm implementation of the plan document's sorting workflow.

The original plan uses three stations (A recognition, B flip, C bin).  The
current hardware profile has one arm and mirrored copies, so this service
implements the same decision chain on one arm:

    pick -> hold at inspect pose -> camera judge -> optional flip -> bin -> retreat

The pose names are deliberately the same as the voice-teaching bridge, so the
operator can teach inspect, flip and bin_ganzhou/nanchang/shenzhen without
changing code.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

from .vision import analyze_package

POSES_FILE = Path(__file__).resolve().parents[1] / "data" / "xiaozhi_poses.json"
CAMERA_URL = os.environ.get("AXIS_CAMERA_URL", "http://127.0.0.1:8101/snapshot")


class SortingError(RuntimeError):
    pass


class SortingService:
    def __init__(self, controller):
        self.controller = controller
        self._lock = threading.RLock()
        self._worker: threading.Thread | None = None
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._state = "idle"
        self._message = "等待开始"
        self._last: dict | None = None
        self._started_at: float | None = None
        self.stats = {
            "total": 0,
            "front": 0,
            "back": 0,
            "flipped": 0,
            "success": 0,
            "failed": 0,
        }

    # ---- public API -----------------------------------------------------
    def status(self) -> dict:
        with self._lock:
            poses = self._load_poses()
            missing = [
                key
                for key in ("pick", "inspect", "flip", "bin_ganzhou", "bin_nanchang", "bin_shenzhen")
                if key not in poses
            ]
            elapsed = 0.0
            if self._started_at:
                elapsed = max(0.0, time.monotonic() - self._started_at)
            return {
                "state": self._state,
                "message": self._message,
                "stats": dict(self.stats),
                "last": self._last,
                "elapsed": round(elapsed, 1),
                "missingPoses": missing,
                "hardware": bool(
                    getattr(self.controller, "mode", "") == "hardware"
                    and getattr(self.controller, "link_open", False)
                ),
                "camera": CAMERA_URL,
                "singleArm": True,
            }

    def analyze(self) -> dict:
        frame = self._capture()
        result = analyze_package(frame)
        with self._lock:
            self._last = {"analysis": result, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        return result

    def start(self) -> dict:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return self.status()
            self._cancel.clear()
            self._pause.clear()
            self._state = "running"
            self._message = "开始分拣"
            if not self._started_at:
                self._started_at = time.monotonic()
            self._worker = threading.Thread(target=self._run, name="sorting-cycle", daemon=True)
            self._worker.start()
        return self.status()

    def pause(self) -> dict:
        with self._lock:
            if self._state == "running":
                self._state = "paused"
                self._message = "已暂停，保持当前位置"
                self._pause.set()
        try:
            self.controller.stop_bus_servos()
        except Exception:
            pass
        return self.status()

    def resume(self) -> dict:
        with self._lock:
            if self._state == "paused":
                self._pause.clear()
                self._state = "running"
                self._message = "继续"
        return self.status()

    def reset(self) -> dict:
        self._cancel.set()
        self._pause.clear()
        with self._lock:
            self._state = "idle"
            self._message = "已复位，统计清零"
            self._started_at = None
            self._last = None
            for key in self.stats:
                self.stats[key] = 0
        threading.Thread(target=self._home, name="sorting-home", daemon=True).start()
        return self.status()

    def shutdown(self) -> None:
        self._cancel.set()
        self._pause.clear()

    # ---- worker ---------------------------------------------------------
    def _run(self) -> None:
        try:
            self._cycle()
            with self._lock:
                if self._state == "running":
                    self._state = "done"
                    self._message = "本轮完成"
        except SortingError as exc:
            with self._lock:
                self._state = "error"
                self._message = str(exc)
                self.stats["failed"] += 1
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._message = f"分拣异常：{exc}"
                self.stats["failed"] += 1
        finally:
            self._pause.clear()
            with self._lock:
                if self._state == "paused":
                    self._state = "error"
                    self._message = "暂停时动作被中止，请复位后重试"

    def _cycle(self) -> None:
        hardware = bool(
            getattr(self.controller, "mode", "") == "hardware"
            and getattr(self.controller, "link_open", False)
        )
        if not hardware:
            raise SortingError("机械臂未连接实机，无法执行分拣动作")
        poses = self._load_poses()
        pick = poses.get("pick")
        inspect = poses.get("inspect") or poses.get("place_approach")
        if not pick:
            raise SortingError("缺少 pick 抓取位，请先示教")
        if not inspect:
            raise SortingError("缺少 inspect 识别位，请先示教识别位")

        self._message = "取件：张开夹爪"
        self._act(lambda: self.controller.set_gripper("open"))
        self._sleep(0.6)
        self._message = "取件：移动到抓取位"
        self._move_pose(pick)
        self._message = "取件：闭合夹爪"
        self._act(lambda: self.controller.set_gripper("close"))
        self._sleep(0.9)

        self._message = "识别：抬到识别位"
        self._move_pose(inspect)
        self._sleep(0.8)
        frame = self._capture()
        analysis = analyze_package(frame)
        if not analysis.get("found"):
            raise SortingError(analysis.get("message") or "识别画面里没有包裹")
        with self._lock:
            self._last = {"analysis": analysis, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            self.stats["total"] += 1
            if analysis["orientation"] == "front":
                self.stats["front"] += 1
            elif analysis["orientation"] == "back":
                self.stats["back"] += 1

        if analysis["orientation"] == "misaligned":
            raise SortingError("包裹摆放不正，请扶正后重新开始")

        if analysis["orientation"] == "back":
            flip = poses.get("flip")
            if not flip:
                raise SortingError("识别为反面，但缺少 flip 翻面位，请先示教")
            self._message = "翻面：腕部翻转 180°"
            self._move_pose(flip)
            with self._lock:
                self.stats["flipped"] += 1

        destination = analysis.get("destination", "ganzhou")
        bin_key = f"bin_{destination}"
        bin_pose = poses.get(bin_key) or poses.get("place")
        if not bin_pose:
            raise SortingError(f"缺少 {bin_key} 或 place 放置位，请先示教")
        self._message = f"分拣：放入{destination}格口"
        self._move_pose(bin_pose)
        self._message = "分拣：松开夹爪"
        self._act(lambda: self.controller.set_gripper("open"))
        self._sleep(0.7)

        retreat = poses.get("retreat")
        if retreat:
            self._message = "退出"
            self._move_pose(retreat)
        with self._lock:
            self.stats["success"] += 1
            self._message = f"完成：{analysis['orientation']} → {destination}"

    # ---- helpers --------------------------------------------------------
    def _act(self, fn):
        if self._cancel.is_set():
            raise SortingError("已取消")
        fn()

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._cancel.is_set():
                raise SortingError("已取消")
            while self._pause.is_set():
                if self._cancel.is_set():
                    raise SortingError("已取消")
                time.sleep(0.05)
            time.sleep(min(0.05, end - time.monotonic()))

    def _load_poses(self) -> dict:
        try:
            return json.loads(POSES_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _move_pose(self, pose: dict, time_ms: int = 1600) -> None:
        pulses = [int(value) for value in pose.get("pulses", [])]
        if len(pulses) != 6:
            raise SortingError("姿态数据不完整")
        items = [{"channel": index + 1, "pulse": pulses[index]} for index in range(5)]
        self._act(lambda: self.controller.set_bus_servos(items, time_ms))
        self._sleep(max(0.6, time_ms / 1000 + 0.25))

    def _capture(self) -> bytes:
        try:
            with urllib.request.urlopen(CAMERA_URL, timeout=6) as response:
                return response.read()
        except Exception as exc:
            raise SortingError(f"摄像头取图失败：{exc}") from exc

    def _home(self) -> None:
        try:
            if getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False):
                self.controller.set_bus_servos(
                    [{"channel": channel, "pulse": 1500} for channel in range(1, 6)],
                    1200,
                )
                self.controller.set_gripper("open")
        except Exception:
            pass
