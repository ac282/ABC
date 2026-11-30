"""Fixed overhead camera + four-point planar calibration pick service."""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

from .vision import detect_color

CAMERA_URL = "http://127.0.0.1:8101/snapshot"
CAL_FILE = Path(__file__).resolve().parent.parent / "data" / "overhead_calibration.json"

# Reference J1 arm geometry (mm), from 010-机械爪与OpenMV开发/esp32/config.py.
L0, L1, L2, L3 = 170.0, 105.0, 75.0, 185.0


class OverheadError(RuntimeError):
    pass


def _arm_pulses(x: float, y: float, z: float) -> list[int] | None:
    """Reference kinematic mapping x=left/right mm, y=forward mm, z=height mm."""
    if y < 0:
        return None
    best = None
    for alpha in range(-25, -66, -1):
        xx, yy, zz = x * 10.0, y * 10.0, z * 10.0
        if xx == 0 and yy != 0:
            th6 = 0.0
        elif xx > 0 and yy == 0:
            th6 = 90.0
        elif xx < 0 and yy == 0:
            th6 = -90.0
        else:
            th6 = math.atan(xx / yy) * 180.0 / math.pi
        reach = math.hypot(xx, yy) - L3 * math.cos(math.radians(alpha))
        height = zz - L0 - L3 * math.sin(math.radians(alpha))
        if height < -L0 or math.hypot(reach, height) > L1 + L2:
            continue
        ccc = math.acos(max(-1.0, min(1.0, reach / math.hypot(reach, height))))
        bbb = (reach * reach + height * height + L1 * L1 - L2 * L2) / (
            2 * L1 * math.hypot(reach, height)
        )
        if not -1.0 <= bbb <= 1.0:
            continue
        zf = -1 if height < 0 else 1
        th5 = (ccc * zf + math.acos(bbb)) * 180.0 / math.pi
        if not 0.0 <= th5 <= 180.0:
            continue
        aaa = -(reach * reach + height * height - L1 * L1 - L2 * L2) / (2 * L1 * L2)
        if not -1.0 <= aaa <= 1.0:
            continue
        th4 = 180.0 - math.acos(aaa) * 180.0 / math.pi
        th3 = alpha - th5 + th4
        if not -135.0 <= th4 <= 135.0 or not -90.0 <= th3 <= 90.0:
            continue
        pulses = [
            int(1500 - 2000.0 * th6 / 270.0),
            int(1500 + 2000.0 * (th5 - 90) / 270.0),
            int(1500 + 2000.0 * th4 / 270.0),
            int(1500 + 2000.0 * th3 / 270.0),
        ]
        best = pulses
        if y > 215:
            break
    return best


class OverheadService:
    def __init__(self, controller):
        self.controller = controller
        self.lock = threading.Lock()
        self.points: list[dict] = []
        self.H: np.ndarray | None = None
        self.state = "idle"
        self.message = "未标定"
        self.last: dict | None = None
        self.grasp_z = 50.0
        self.approach_z = 110.0
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(CAL_FILE.read_text(encoding="utf-8"))
            self.points = data.get("points", [])
            self.grasp_z = float(data.get("graspZ", 50))
            self.approach_z = float(data.get("approachZ", 110))
            self._recompute()
            if self.H is not None:
                self.message = "已加载四点标定"
        except Exception:
            pass

    def _recompute(self) -> None:
        if len(self.points) != 4:
            self.H = None
            return
        a = []
        for point in self.points:
            u, v = point["pixel"]
            x, y = point["world"]
            a.append([u, v, 1, 0, 0, 0, -x * u, -x * v, -x])
            a.append([0, 0, 0, u, v, 1, -y * u, -y * v, -y])
        _, _, vt = np.linalg.svd(np.asarray(a, dtype=float))
        h = vt[-1].reshape(3, 3)
        if abs(h[2, 2]) > 1e-12:
            h = h / h[2, 2]
        self.H = h

    def calibrate(self, points: list[dict], grasp_z: float, approach_z: float) -> dict:
        if len(points) != 4:
            raise OverheadError("需要正好 4 个标定点")
        self.points = points
        self.grasp_z = float(grasp_z)
        self.approach_z = float(approach_z)
        self._recompute()
        if self.H is None:
            raise OverheadError("四点退化，无法计算单应矩阵")
        CAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        CAL_FILE.write_text(
            json.dumps(
                {"points": points, "graspZ": self.grasp_z, "approachZ": self.approach_z},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        self.message = "四点标定已保存"
        return self.status()

    def _pixel_to_world(self, u: float, v: float) -> tuple[float, float] | None:
        if self.H is None:
            return None
        p = self.H @ np.array([u, v, 1.0])
        if abs(p[2]) < 1e-9:
            return None
        return float(p[0] / p[2]), float(p[1] / p[2])

    def status(self) -> dict:
        return {
            "state": self.state,
            "message": self.message,
            "calibrated": self.H is not None,
            "points": self.points,
            "graspZ": self.grasp_z,
            "approachZ": self.approach_z,
            "last": self.last,
        }

    def _move(self, pulses: list[int], ms: int = 1200) -> None:
        servos = [{"channel": i + 1, "pulse": pulses[i]} for i in range(4)]
        servos.append({"channel": 5, "pulse": 1500})
        self.controller.set_bus_servos(servos, ms)
        time.sleep(ms / 1000.0 + 0.3)

    def pick(self, color: str) -> dict:
        if not (getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False)):
            raise OverheadError("机械臂未连接实机")
        if self.H is None:
            raise OverheadError("还没有四点标定")
        with urllib.request.urlopen(CAMERA_URL, timeout=5) as response:
            frame = response.read()
        det = detect_color(frame, color, min_fill=0.20, max_area_fraction=0.60)
        self.last = det
        if not det.get("found"):
            raise OverheadError(f"俯拍画面没有识别到{color}")
        u = det["center"][0] * 640.0
        v = det["center"][1] * 480.0
        world = self._pixel_to_world(u, v)
        if world is None:
            raise OverheadError("像素坐标转换失败")
        x, y = world
        approach = _arm_pulses(x, y, self.approach_z)
        grasp = _arm_pulses(x, y, self.grasp_z)
        if approach is None or grasp is None:
            raise OverheadError(f"目标超出机械臂可达范围：x={x:.0f} y={y:.0f}")
        with self.lock:
            self.state = "moving"
            self.message = f"目标 x={x:.0f}mm y={y:.0f}mm"
            try:
                self.controller.set_bus_servo(6, 1200, 500)
                self._move(approach, 1200)
                self._move(grasp, 1200)
                self.controller.set_bus_servo(6, 1700, 800)
                time.sleep(1.0)
                self._move(approach, 1200)
                self.state = "done"
                self.message = "俯拍抓取完成"
                return self.status()
            except Exception:
                self.state = "error"
                self.message = "俯拍抓取失败"
                raise
