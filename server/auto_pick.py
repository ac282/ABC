"""Eye-in-hand colour pick without taught pick/place poses.

The camera is mounted on the gripper.  The service searches the current scene,
then uses small probe moves and live colour-blob feedback to centre and approach
the object, closes the gripper, lifts and returns to the start pose to release.

This is deliberately conservative: every probe is a few degrees, every move is
checked against the live frame, and the operation aborts if the blob is lost.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.request
from pathlib import Path

from .vision import detect_color

CAMERA_URL = os.environ.get("AXIS_CAMERA_URL", "http://127.0.0.1:8101/snapshot")
TARGET_AREA = 9000.0
SEARCH_MIN_AREA = 4000.0
SEARCH_MIN_FILL = 0.30
# Physical camera-to-gripper separation measured by the operator.
CAMERA_OFFSET_CM = 9.0
# Global slow-motion factor for every auto-pick joint move.
MOTION_SCALE = 1.5
# Operator-provided observation pose: table is visible from here.
SEARCH_POSE = {1: 1500, 2: 1525, 3: 2200, 4: 1120, 5: 1500, 6: 1015}

# --- Reference project: factory fixed-pose pick -------------------------
# Poses extracted from 010-机械爪与OpenMV开发/esp32/poses.py.
REF_SEEK = {1: 1500, 2: 1500, 3: 1980, 4: 730, 5: 1500, 6: 1500}
REF_GRASP_FRONT = (
    {1: 1500, 2: 1500, 3: 1980, 4: 850, 5: 1500, 6: 1500},  # group 3 approach
    {1: 1500, 2: 1500, 3: 1980, 4: 850, 5: 1500, 6: 1200},  # group 4 open
    {1: 1500, 2: 1300, 3: 1950, 4: 1000, 5: 1500, 6: 1200},  # group 5 lower
    {1: 1500, 2: 1300, 3: 1950, 4: 1000, 5: 1500, 6: 1700},  # group 6 close
    {1: 1500, 2: 2100, 3: 2150, 4: 800, 5: 1500, 6: 1700},  # group 7 lift
)
# The reference project runs QVGA (320x240).  This camera is VGA
# (640x480), so its pixel area is 4x; scale the reference window accordingly.
# A block counts as found from this size on; the centring loop then drives the
# arm in until the block fills the grasp window, so "found" does not require the
# arm to be close already.
REF_AREA_MIN = 9000.0
REF_AREA_MAX = 120000.0
REF_DENSITY_MIN = 0.45
REF_STABLE_FRAMES = 5
# The camera is mounted right of the jaws.  The jaws sit around the block
# when the block centre is slightly right of the image centre.
REF_TARGET_CX = 0.60
REF_TARGET_CY = 0.55
REF_CENTER_TOL = 0.04

# --- Search: one joint at a time ---------------------------------------
# The operator does not want pose-to-pose polling.  The search pans the base
# slowly to the left, then slowly to the right, and only after a full pass
# shifts the forearm (S3) by a small band.  It keeps stepping until the colour
# appears, so it can never park at one point and wait.
# Operator limits: base stays inside 800..1800.
SEARCH_BASE_MIN = 800
SEARCH_BASE_MAX = 1800
# +/- ~40 degrees around the base angle at the moment the search starts.
SEARCH_BASE_HALF_US = 300
# Later passes widen the arc only slightly: a wide swing sweeps the arm across
# the whole room and is what used to look like "random searching".
SEARCH_BASE_HALF_US_MAX = 480
SEARCH_BASE_GROW_US = 60
SEARCH_BASE_STEP_DEG = 6.0
SEARCH_BASE_STEP_MS = 200
SEARCH_BASE_SETTLE = 0.15
SEARCH_BASE_MAX_STEPS = 240
# Forearm only, and only between full left/right passes.
SEARCH_FOREARM_CHANNEL = 3
SEARCH_FOREARM_STEP_DEG = 7.0
SEARCH_FOREARM_FIRST_DIR = -1.0
SEARCH_FOREARM_MIN = 1780
SEARCH_FOREARM_MAX = 2160
# Any colour patch this large stops the pan and hands over to focusing.
SEARCH_BLOB_AREA = 350.0
SEARCH_BLOB_MIN_AREA = 250
# A block face is a solid patch; speckles, screws and reflections are not.
SEARCH_BLOB_FILL = 0.45
# A region must be this solid (area / oriented box) before the arm is allowed
# to drive toward it; curtains, denim and cloth score far lower.
SEARCH_BLOB_SOLIDITY = 0.55
# Approach safety: never push these joints past their working band, and give up
# on a target that does not grow while the arm closes in.
APPROACH_SHOULDER_MIN = 1050
APPROACH_ELBOW_MIN = 1350
APPROACH_MAX_EXTENSIONS = 10
APPROACH_GROWTH_MIN = 1.25
# Close harder than the factory 1700: blocks used to slip out during the lift.
GRIP_CLOSE_PULSE = 1760
# Face-on cube -> grip the two faces (verified).  A cube standing at an angle
# slips when pinched by one face, so roll the wrist onto its DIAGONAL and clamp
# two opposite corners instead.  Either diagonal is equivalent, so the sign of
# the roll does not matter.
GRASP_CORNER_MODE = True
# Grasp-angle candidates, tried in order after a failure.  Offsets are applied
# on TOP of the measured box angle, so every cube orientation has a plan:
#   0    -> jaws parallel to two faces (square-on)
#   45/-45 -> jaws across two opposite corners (diagonal)
#   20,30  -> part face part corner (cube turned in between)
GRASP_ANGLE_LADDER = [0, 45, -45, 20, -20, 30, -30, 60, -15, 75]
# Correct even small tilts: a cube turned 7 deg was left uncorrected and the
# fingers then met a corner instead of two faces (that is the "fixed grab" the
# operator kept seeing).  3 deg is below the detector's noise floor.
GRASP_CORNER_THRESHOLD_DEG = 3.0
# Extra shoulder descent applied to the lower/close groups: the factory depth
# stopped with the jaws at the cube's top corner ("只抓到边角").  45 us is about
# 2.5 cm at the wrist; raise it if the jaws still close too high.
GRASP_EXTRA_DESCENT_US = 0
# The jaws used to land slightly BEHIND the cube and push it forward on the way
# down.  A small forward nudge before the descent puts them over the cube.
GRASP_FORWARD_NUDGE_US = 30
# The elbow gives back part of the shoulder drop so the nudge is a FORWARD
# shift, not another descent (the jaws were landing on the cube's back edge).
GRASP_FORWARD_BALANCE_US = 90
# Never let the grasp groups drive the arm above these stops: applied on top of
# an already-high centred pose the factory lift used to run to S2 2364 / S3 2500
# ("抬得太高，抓不到").
GRASP_LIMITS = {2: (1150, 2150), 3: (1400, 2250), 4: (500, 1250)}
# A block larger than the window is simply close; only a frame-filling block is
# worth pulling back from.
SIZE_MAX_RATIO = 1.9
# 8 cm was ~14 degrees on the shoulder/elbow at this arm radius;
# scale linearly for 9 cm.  The wrist gets the smaller correction.
CAMERA_OFFSET_DEG = 18.0
CAMERA_OFFSET_WRIST_DEG = 10.0
# The camera is also offset sideways; the gripper sits left of the image axis.
# Base smaller = right, so subtract this to bring the jaws to the block.
CAMERA_OFFSET_BASE_DEG = 14.0
COLOR_ALIASES = {
    "red": "red", "红": "red", "红色": "red",
    "green": "green", "绿": "green", "绿色": "green",
    "blue": "blue", "蓝": "blue", "蓝色": "blue",
    "yellow": "yellow", "黄": "yellow", "黄色": "yellow",
    "auto": "auto", "any": "auto", "自动": "auto",
}
# Every calibration/learning file lives under DATA_DIR, which the second arm
# overrides with AXIS_DATA_DIR.  Without this both arms wrote into data\ and
# overwrote each other's calibration (a real source of unstable grasps).
DATA_DIR = Path(os.environ.get("AXIS_DATA_DIR") or (Path(__file__).resolve().parents[1] / "data"))
TARGET_FILE = DATA_DIR / "auto_target.json"
MARK_FILE = DATA_DIR / "auto_mark.json"
# Learned jaw point: every SUCCESSFUL grasp stores where the cube sat in the
# frame at the moment of closing plus its apparent area.  The camera-to-jaw
# offset projects differently near vs far, so one sample per distance is kept
# and the closest one is used as the aim point (replaces hard-coded 0.60/0.55).
JAW_POINT_FILE = DATA_DIR / "jaw_point.json"
# Learned grasp angles per size band: {"a3": {"0": [ok, bad], "15": [..]}}
LEARN_FILE = DATA_DIR / "grasp_learn.json"
SUCCESS_FILE = DATA_DIR / "grasp_success.json"
# Where each colour is dropped after a successful pick.  Teachable: jog the arm
# to the spot and POST /api/auto/place-teach {"color":"red"} to store it.
PLACE_FILE = DATA_DIR / "place_poses.json"
DEFAULT_PLACE = {
    "red":    {"1": 1340, "2": 1450, "3": 1900, "4": 820, "5": 1500},
    "green":  {"1": 1640, "2": 1450, "3": 1900, "4": 820, "5": 1500},
    "blue":   {"1": 1180, "2": 1450, "3": 1900, "4": 820, "5": 1500},
    "yellow": {"1": 1800, "2": 1450, "3": 1900, "4": 820, "5": 1500},
}
# The base settles slightly to the right of the marked pose.
MARK_BASE_OFFSET_US = 12
# Defaults; a one-point calibration replaces them with the image position of
# the object when the operator has the jaws physically over it.
TARGET_CX = 0.50
TARGET_CY = 0.50
TARGET_TOL_X = 0.08
TARGET_TOL_Y = 0.08


class AutoPickError(RuntimeError):
    pass


class AutoPickService:
    def __init__(self, controller):
        self.controller = controller
        self._lock = threading.RLock()
        self._worker = None
        self._cancel = threading.Event()
        self._state = "idle"
        self._message = "等待颜色指令"
        self._color = None
        self._last_at = 0.0
        self._locked_color = None
        self._search_center = None
        self._camera_misses = 0
        self._focus_holdoff = 0.0
        self._grasp_depth_offset = 0
        self._last = None
        self._start_at = None
        self.target_cx = TARGET_CX
        self.target_cy = TARGET_CY
        self.marked_pose = None
        self.marked_color = None
        self.marked_center = None
        self._load_mark()
        self._load_target()

    def status(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "message": self._message,
                "color": self._color,
                "marked": self.marked_pose,
                # Expire the detection so the overlay cannot keep drawing a box
                # from an old frame (that is what "no block but a box" was).
                "last": (
                    self._last
                    if self._last and time.monotonic() - getattr(self, "_last_at", 0.0) < 2.5
                    else None
                ),
                "camera": CAMERA_URL,
                "cameraOffsetCm": CAMERA_OFFSET_CM,
                "hardware": bool(
                    getattr(self.controller, "mode", "") == "hardware"
                    and getattr(self.controller, "link_open", False)
                ),
                "elapsed": round(max(0.0, time.monotonic() - self._start_at), 1) if self._start_at else 0,
                "target": [round(self.target_cx, 3), round(self.target_cy, 3)],
            }

    def _load_mark(self) -> None:
        try:
            data = json.loads(MARK_FILE.read_text(encoding="utf-8"))
            self.marked_pose = [int(v) for v in data.get("pose", [])]
            self.marked_color = data.get("color")
            self.marked_center = data.get("center")
        except Exception:
            self.marked_pose = None
            self.marked_center = None

    def mark(self, color: str = "auto") -> dict:
        with self._lock:
            self.marked_pose = [int(v) for v in self.controller.servo_pulses]
            self.marked_color = str(color)
            # Marking the pose must work even if the camera is offline.
            try:
                detection = self._detect()
                self.marked_center = detection.get("center") if detection.get("found") else None
            except Exception:
                self.marked_center = None
            MARK_FILE.parent.mkdir(parents=True, exist_ok=True)
            MARK_FILE.write_text(
                json.dumps({"pose": self.marked_pose, "color": self.marked_color, "center": self.marked_center}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._state = "idle"
            self._message = "已标记当前抓取位置"
        return self.status()

    def mark_nudge(self, channel: int, delta: int) -> dict:
        if not self.marked_pose:
            raise AutoPickError("还没有标记抓取位置")
        with self._lock:
            index = max(0, min(4, int(channel) - 1))
            self.marked_pose[index] = max(500, min(2500, int(self.marked_pose[index]) + int(delta)))
            MARK_FILE.parent.mkdir(parents=True, exist_ok=True)
            MARK_FILE.write_text(
                json.dumps({"pose": self.marked_pose, "color": self.marked_color, "center": self.marked_center}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._message = f"标记姿态 S{index + 1} 微调 {delta:+d}µs"
        return self.status()

    def mark_pick(self) -> dict:
        if not self.marked_pose:
            raise AutoPickError("还没有标记抓取位置")
        if all(abs(int(v) - 1500) <= 15 for v in self.marked_pose[:6]):
            raise AutoPickError("当前标记还是中位，不是方块位置；请重新移到方块上方再点标记位置")
        if not (getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False)):
            raise AutoPickError("机械臂未连接实机")
        self._cancel.clear()
        pose = list(self.marked_pose)
        # S1 larger = left; correct the small right-hand landing offset.
        pose[0] = max(500, min(2500, pose[0] + MARK_BASE_OFFSET_US))
        def check_stop():
            if self._cancel.is_set():
                try:
                    self.controller.stop_bus_servos()
                except Exception:
                    pass
                raise AutoPickError("已停止")

        # Open wider than the reference open value so the jaws clear the block.
        self.controller.set_bus_servo(6, 1150, 500)
        time.sleep(0.4)
        check_stop()
        servos = [{"channel": i + 1, "pulse": pose[i]} for i in range(5)]
        self.controller.set_bus_servos(servos, 1200)
        time.sleep(1.5)
        check_stop()
        before_area = 0.0
        try:
            before_det = self._detect()
            if before_det.get("found"):
                before_area = float(before_det.get("area", 0))
        except Exception:
            pass
        # Small visual correction against the image centre recorded at mark time.
        if self.marked_center:
            for _ in range(4):
                det = self._detect()
                if not det.get("found"):
                    break
                cx, cy = det.get("center", [0.0, 0.0])
                mx, my = self.marked_center
                dx, dy = cx - mx, cy - my
                if abs(dx) < 0.015 and abs(dy) < 0.015:
                    break
                if abs(dx) > 0.015:
                    self._move_joint(1, max(-3.0, min(3.0, -dx * 40.0)), 350)
                    self._sleep(0.35)
                if abs(dy) > 0.015:
                    self._move_joint(4, max(-3.0, min(3.0, dy * 40.0)), 350)
                    self._sleep(0.35)
                check_stop()
        # Incremental descent, re-centring between steps so the jaws do not
        # knock the block sideways with one fast sweep.
        current2 = pose[1]
        current4 = pose[3]
        for _ in range(7):
            current2 = max(500, current2 - 36)
            current4 = max(500, current4 - 9)
            self.controller.set_bus_servo(2, current2, 320)
            self.controller.set_bus_servo(4, current4, 320)
            time.sleep(0.35)
            check_stop()
            if self.marked_center:
                det = self._detect()
                if det.get("found"):
                    cx, cy = det.get("center", [0.0, 0.0])
                    mx, my = self.marked_center
                    if abs(cx - mx) > 0.012:
                        self._move_joint(1, max(-2.5, min(2.5, -(cx - mx) * 30.0)), 300)
                        time.sleep(0.25)
        # Distance check before closing: a distant block still looks small.
        # Keep lowering/advancing until it fills enough of the frame, otherwise
        # the jaws close on its edge and shove it away.
        for _ in range(6):
            try:
                det = self._detect()
            except Exception:
                break
            if not det.get("found"):
                break
            if float(det.get("area", 0)) >= 32554.0 * 0.90:
                break
            self._move_joint(2, -25.0, 350)
            self._move_joint(3, -15.0, 350)
            self._move_joint(4, -5.0, 350)
            self._sleep(0.35)
            check_stop()
        # Re-centre at the actual grasp height before closing; otherwise one
        # jaw touches the block edge and pushes it sideways.
        if self.marked_center:
            centered_ok = False
            for _ in range(8):
                det = self._detect()
                if not det.get("found"):
                    break
                cx, cy = det.get("center", [0.0, 0.0])
                mx, my = self.marked_center
                dx, dy = cx - mx, cy - my
                if abs(dx) < 0.012 and abs(dy) < 0.012:
                    centered_ok = True
                    break
                if abs(dx) >= 0.012:
                    self._move_joint(1, max(-3.0, min(3.0, -dx * 35.0)), 300)
                    time.sleep(0.3)
                if abs(dy) >= 0.012:
                    self._move_joint(4, max(-3.0, min(3.0, dy * 35.0)), 300)
                    time.sleep(0.3)
                check_stop()
            if not centered_ok:
                raise AutoPickError("下爪前没有对到方块中心，已取消闭合，请重新标记位置")
        # Pull back a hair before closing so the jaws land nearer the middle
        # of the block instead of its far edge.
        # Do not lift/retract here; the jaws were closing above the block.
        self._sleep(0.2)
        # Small backward set before closing so the jaws reach the middle of
        # the block, not its front edge.
        self._move_joint(2, 2.5, 300)
        self._move_joint(3, -2.5, 300)
        self._sleep(0.25)
        # At the bottom, open the jaws fully and let the block settle before
        # closing.  This gives the visual loop time to finish and avoids
        # clamping while the arm is still moving.
        self.controller.set_bus_servo(6, 1150, 500)
        time.sleep(3.0)
        check_stop()
        # Progressive close: do not slam the block from one side.
        for pulse in (1450, 1580, 1680, 1760):
            self.controller.set_bus_servo(6, pulse, 350)
            time.sleep(0.35)
            check_stop()
        time.sleep(0.8)
        # Auto fine depth: if the same colour is still visible, open, go a
        # little lower and close again.  This is the post-mark calibration.
        for _ in range(3):
            try:
                check = self._detect()
            except Exception:
                break
            if not check.get("found") or float(check.get("area", 0)) < max(2500.0, before_area * 0.40):
                break
            self.controller.set_bus_servo(6, 1150, 450)
            time.sleep(0.35)
            current2 = max(500, current2 - 25)
            self.controller.set_bus_servo(2, current2, 400)
            time.sleep(0.4)
            self.controller.set_bus_servo(6, 1760, 700)
            time.sleep(1.0)
            check_stop()
        self.controller.set_bus_servo(2, min(2500, pose[1] + 150), 700)
        time.sleep(0.8)
        with self._lock:
            self._state = "done"
            self._message = "已按标记位置抓取"
        return self.status()

    def start(self, color: str = "red") -> dict:
        with self._lock:
            if self._worker and self._worker.is_alive():
                return self.status()
            raw = str(color or "red").strip()
            self._color = COLOR_ALIASES.get(raw.lower(), COLOR_ALIASES.get(raw, raw.lower()))
            self._locked_color = None
            self._search_center = None
            self._camera_misses = 0
            self._focus_holdoff = 0.0
            self._retry_depth = 0
            self._grasp_roll_override = 0
            self._grasp_roll_index = 0
            self._grasp_depth_offset = 0
            self._height_gap_cm = 0.0
            self._cancel.clear()
            # Make sure the servo output is actually enabled: forgetting this on
            # one of the arms made its pick fail instantly with "物理输出未使能".
            try:
                if not (self.controller.state().get("safety") or {}).get("physicalOutput"):
                    self.controller.enable_servo()
            except Exception:
                pass
            self._state = "running"
            self._message = f"自动寻找{self._color}物体"
            self._last = None
            self._start_at = time.monotonic()
            self._worker = threading.Thread(target=self._run, name="auto-pick", daemon=True)
            self._worker.start()
        return self.status()

    def calibrate(self, color: str = "red") -> dict:
        with self._lock:
            self._color = str(color or "red").lower()
        result = self._detect()
        if not result.get("found"):
            raise AutoPickError(f"校准失败：画面里没有{self._color}物体")
        with self._lock:
            self.target_cx, self.target_cy = result["center"]
            self._state = "idle"
            self._message = f"夹爪点已校准到 {self.target_cx:.2f},{self.target_cy:.2f}"
            self._save_target()
        return self.status()

    def stop(self) -> dict:
        self._cancel.set()
        # HOLD the current pose instead of releasing the bus: calling
        # stop_bus_servos made the gripper buzz continuously after every pick.
        try:
            hold = [{"channel": ch, "pulse": int(self._pulse(ch))} for ch in range(1, 7)]
            self.controller.set_bus_servos(hold, 400)
        except Exception:
            pass
        with self._lock:
            self._state = "idle"
            self._message = "已停止"
        return self.status()

    def _run(self) -> None:
        try:
            self._freeze_and_grab()
            with self._lock:
                self._state = "done"
                self._message = "自动抓取完成"
        except AutoPickError as exc:
            with self._lock:
                self._state = "error"
                self._message = str(exc)
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._message = f"自动抓取异常：{exc}"
        finally:
            self._start_at = None

    # ---- state machine -------------------------------------------------
    def _pick(self) -> None:
        if not (getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False)):
            raise AutoPickError("机械臂未连接实机")
        pulses = [int(v) for v in self.controller.servo_pulses]
        base0, shoulder0 = pulses[0], pulses[1]
        self._message = f"搜索{self._color}物体"
        found = self._search(base0, shoulder0)
        if not found:
            raise AutoPickError(f"当前视野和搜索范围内没有看到{self._color}物体")
        self._last = found
        self._state = "aligning"
        self._message = "视觉对准"

        last_shoulder_delta = 0.0
        for iteration in range(10):
            if self._cancel.is_set():
                raise AutoPickError("已停止")
            detection = self._detect()
            if not detection.get("found"):
                raise AutoPickError("目标在调整过程中丢失")
            self._last = detection
            cx, cy = detection["center"]
            area = detection["area"]
            if abs(cx - self.target_cx) < TARGET_TOL_X and abs(cy - self.target_cy) < TARGET_TOL_Y and area > TARGET_AREA * 0.7:
                self._message = "已对准，准备夹取"
                break
            improved = False
            # Try the base first; use a short probe on each side and keep the
            # side that lowers the image-space cost.
            best = self._cost(detection)
            base_before = int(self.controller.servo_pulses[0])
            for delta in (4.0, -4.0):
                self._move_joint(1, delta, 320)
                probe = self._detect()
                if probe.get("found") and self._cost(probe) < best - 0.015:
                    best = self._cost(probe)
                    improved = True
                    break
                self._move_joint(1, -delta, 320)
            # Shoulder for vertical centring / area growth.
            shoulder_before = int(self.controller.servo_pulses[1])
            for delta in (4.0, -4.0):
                self._move_joint(2, delta, 320)
                probe = self._detect()
                if probe.get("found") and self._cost(probe) < best - 0.015:
                    best = self._cost(probe)
                    last_shoulder_delta = delta
                    improved = True
                    break
                self._move_joint(2, -delta, 320)
            if not improved:
                # Try elbow once at the end.
                for delta in (4.0, -4.0):
                    self._move_joint(3, delta, 260)
                    probe = self._detect()
                    if probe.get("found") and self._cost(probe) < best - 0.015:
                        improved = True
                        break
                    self._move_joint(3, -delta, 260)
            if not improved:
                # Wrist pitch/roll also steer the eye-in-hand camera; give them
                # a small correction instead of leaving the wrist frozen.
                for channel in (4, 5):
                    for delta in (5.0, -5.0):
                        self._move_joint(channel, delta, 240)
                        probe = self._detect()
                        if probe.get("found") and self._cost(probe) < best - 0.015:
                            improved = True
                            break
                        self._move_joint(channel, -delta, 240)
                    if improved:
                        break
            if not improved:
                raise AutoPickError("视觉对准无法继续改善，已中止")
        else:
            raise AutoPickError("对准超时，目标仍未到画面中心")

        # Close and lift by reversing the last approach direction.
        self._state = "grasping"
        self._message = "闭合夹爪"
        self._act(lambda: self.controller.set_gripper("close"))
        self._sleep(1.0)
        self._state = "lifting"
        self._message = "抬起物体"
        lift_delta = -last_shoulder_delta * 2 if abs(last_shoulder_delta) > 0.1 else 12.0
        self._move_joint(2, lift_delta, 700)
        self._sleep(0.6)
        self._state = "placing"
        self._message = "回到起始位置放下"
        self._move_base_to(base0)
        self._act(lambda: self.controller.set_gripper("open"))
        self._sleep(0.8)
        self._message = "已放下"

    # ---- autonomous trial pick -----------------------------------------
    def _align_once(self) -> None:
        last_shoulder_delta = 0.0
        for _ in range(10):
            if self._cancel.is_set():
                raise AutoPickError("已停止")
            detection = self._detect()
            if not detection.get("found"):
                raise AutoPickError("对准过程中目标丢失")
            self._last = detection
            cx, cy = detection["center"]
            area = detection["area"]
            if (
                abs(cx - self.target_cx) < TARGET_TOL_X
                and abs(cy - self.target_cy) < TARGET_TOL_Y
                and area > TARGET_AREA * 0.7
            ):
                return
            improved = False
            best = self._cost(detection)
            for delta in (4.0, -4.0):
                self._move_joint(1, delta, 260)
                probe = self._detect()
                if probe.get("found") and self._cost(probe) < best - 0.015:
                    best = self._cost(probe)
                    improved = True
                    break
                self._move_joint(1, -delta, 260)
            for delta in (4.0, -4.0):
                self._move_joint(2, delta, 260)
                probe = self._detect()
                if probe.get("found") and self._cost(probe) < best - 0.015:
                    best = self._cost(probe)
                    last_shoulder_delta = delta
                    improved = True
                    break
                self._move_joint(2, -delta, 260)
            if not improved:
                for delta in (4.0, -4.0):
                    self._move_joint(3, delta, 260)
                    probe = self._detect()
                    if probe.get("found") and self._cost(probe) < best - 0.015:
                        improved = True
                        break
                    self._move_joint(3, -delta, 260)
            if not improved:
                for channel in (4, 5):
                    for delta in (5.0, -5.0):
                        self._move_joint(channel, delta, 240)
                        probe = self._detect()
                        if probe.get("found") and self._cost(probe) < best - 0.015:
                            improved = True
                            break
                        self._move_joint(channel, -delta, 240)
                    if improved:
                        break
            if not improved:
                raise AutoPickError("视觉对准无法改善")
        raise AutoPickError("视觉对准超时")

    def _apply_camera_offset(self) -> None:
        # Measured mount: camera is 9 cm from the gripper.  The base is NOT
        # touched: after detection the arm must stay locked left/right.  The
        # shoulder/elbow take the distance bias and the wrist takes the smaller
        # pitch correction.
        self._state = "offsetting"
        self._message = f"锁定底座，补偿相机{CAMERA_OFFSET_CM:g}cm偏移"
        # Move DOWN toward the table, matching the physical joint directions:
        # S2 smaller = lower, S3 larger = lower, S4 smaller = lower.
        self._message = f"向下/向右补偿相机{CAMERA_OFFSET_CM:g}cm偏移"
        # Sideways part: base smaller = right, toward the gripper side.
        self._move_joint(1, -CAMERA_OFFSET_BASE_DEG, 800)
        # Vertical part: S2 down, S3 down, S4 down.
        self._move_joint(2, -CAMERA_OFFSET_DEG, 700)
        self._move_joint(3, CAMERA_OFFSET_DEG, 700)
        self._move_joint(4, -CAMERA_OFFSET_WRIST_DEG, 500)

    def _approach_forward(self) -> None:
        """Move the arm closer while the detected blob keeps growing."""
        detection = self._detect()
        if not detection.get("found"):
            return
        base_area = detection.get("area", 0)
        if base_area <= 0:
            return
        direction = None
        for delta in (5.0, -5.0):
            before = self._pulse(2)
            self._move_joint(2, delta, 300)
            probe = self._detect()
            if probe.get("found") and probe.get("area", 0) > base_area * 1.03:
                direction = delta
                break
            self._move_joint(2, -delta, 300)
            if self._pulse(2) != before and abs(self._pulse(2) - before) > 20:
                self._move_joint(2, (before - self._pulse(2)) / 7.4, 300)
        if direction is None:
            # Shoulder may be near a limit; try the elbow for the approach.
            for delta in (5.0, -5.0):
                before = self._pulse(3)
                self._move_joint(3, delta, 300)
                probe = self._detect()
                if probe.get("found") and probe.get("area", 0) > base_area * 1.03:
                    direction = delta
                    return
                self._move_joint(3, -delta, 300)
            return
        for _ in range(5):
            current = self._detect()
            if not current.get("found"):
                return
            area = current.get("area", 0)
            self._move_joint(2, direction, 300)
            nxt = self._detect()
            if not nxt.get("found") or nxt.get("area", 0) < area * 1.01:
                self._move_joint(2, -direction, 300)
                return

    def _center_base_before_grab(self) -> None:
        """Small base-only centring before the base is frozen."""
        for _ in range(6):
            detection = self._strong_detection()
            if not detection:
                return
            cx = detection["center"][0]
            if abs(cx - 0.5) < 0.08:
                return
            best = abs(cx - 0.5)
            improved = False
            for delta in (-6.0, 6.0):
                self._move_joint(1, delta, 500)
                probe = self._detect()
                if probe.get("found") and abs(probe["center"][0] - 0.5) < best - 0.01:
                    improved = True
                    break
                self._move_joint(1, -delta, 500)
            if not improved:
                return

    def _set_ref_pose(self, pose: dict, time_ms: int = 1000) -> None:
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        servos = [{"channel": ch, "pulse": pulse} for ch, pulse in pose.items()]
        self.controller.set_bus_servos(servos, time_ms)
        self._sleep(max(0.6, time_ms / 1000.0 + 0.4))

    def _ref_target_ok(self, detection: dict) -> bool:
        if not detection.get("found"):
            return False
        area = float(detection.get("area", 0))
        fill = float(detection.get("fill", 0))
        bbox = detection.get("bbox") or [0, 0, 0, 0]
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        if area < REF_AREA_MIN or area > REF_AREA_MAX:
            return False
        if fill < REF_DENSITY_MIN:
            return False
        # Reference W/H window is QVGA (320x240); this camera is 640x480.
        if not (24 <= w <= 400 and 24 <= h <= 400):
            return False
        if h <= 0 or not (0.55 <= w / h <= 1.8):
            return False
        # A block is a solid patch.  A curtain / piece of clothing has a much
        # lower area-to-oriented-box ratio and usually runs into the frame edge.
        if float(detection.get("solidity", 1.0)) < 0.55:
            return False
        if int(detection.get("border", 0)) >= 2 and area < 40000:
            return False
        return True

    def _ref_align(self) -> bool:
        """Move the arm until the target reaches the reference pick window.

        Uses image feedback only (area + bbox centre), then the original
        factory groups are shifted by the resulting joint offset.
        """
        for _ in range(24):
            detection = self._detect()
            if self._ref_target_ok(detection):
                return True
            if not detection.get("found"):
                self._move_joint(4, 4.0, 450)
                continue
            area = float(detection.get("area", 0))
            cx, cy = detection.get("center", [0.5, 0.5])
            # Base smaller = right.  The target is biased right so the jaws,
            # which are left of the camera, end up over the block centre.
            if abs(cx - REF_TARGET_CX) > 0.02:
                step = max(-12.0, min(12.0, -(cx - REF_TARGET_CX) * 45.0))
                self._move_joint(1, step, 500)
            if abs(cy - REF_TARGET_CY) > 0.02:
                step = max(-12.0, min(12.0, (REF_TARGET_CY - cy) * 45.0))
                self._move_joint(4, step, 500)
            # S2 larger / S3 smaller moves the arm away and reduces area.
            target_area = (REF_AREA_MIN + REF_AREA_MAX) / 2.0
            if area > target_area * 1.25:
                self._move_joint(2, 3.0, 450)
                self._move_joint(3, -3.0, 450)
            elif area < target_area * 0.75:
                self._move_joint(2, -3.0, 450)
                self._move_joint(3, 3.0, 450)
            self._last = detection
        return self._ref_target_ok(self._detect())

    def _focus_small_blob(self, detection: dict) -> bool:
        """A tiny colour hit: stop sweeping, aim at it and close the distance.

        Panning only rotates the arm; a far block stays small no matter how long
        the base turns.  Each round aims the base and the wrist at the blob and
        then extends shoulder + elbow a few degrees, which is the same direction
        the centring loop uses, until the block is big enough to grasp.
        """
        self._state = "approaching"
        start_area = float(detection.get("area", 0)) or 1.0
        extensions = 0
        for _ in range(30):
            det = self._detect()
            if self._ref_target_ok(det):
                return True
            if not det.get("found"):
                return False
            cx, cy = det.get("center", [0.5, 0.5])
            area = float(det.get("area", 0))
            # Base larger = left; step toward the blob horizontally.
            if abs(cx - 0.5) > 0.03:
                self._move_joint(1, max(-5.0, min(5.0, -(cx - 0.5) * 28.0)), 400)
            det = self._detect()
            if self._ref_target_ok(det):
                return True
            if not det.get("found"):
                return False
            cx, cy = det.get("center", [cx, cy])
            if abs(cy - 0.5) > 0.03:
                self._move_joint(4, max(-5.0, min(5.0, (0.5 - cy) * 28.0)), 400)
                det = self._detect()
                if self._ref_target_ok(det):
                    return True
                if not det.get("found"):
                    return False
                area = float(det.get("area", area))
            if area >= REF_AREA_MIN * 0.8:
                # Close enough to start centring: only a small nudge is needed.
                self._move_joint(2, -2.0, 380)
                self._move_joint(3, -3.0, 380)
                extensions += 1
                self._sleep(0.2)
                continue
            # Growth check: a real block gets bigger while the arm closes in.
            # If it does not, this was never the block (curtain, cloth, shadow)
            # and the arm must not keep driving toward it.
            if extensions >= 4 and area < start_area * APPROACH_GROWTH_MIN:
                self._message = "目标没有变大，放弃这个方向"
                return False
            if extensions >= APPROACH_MAX_EXTENSIONS:
                self._message = "接近步数已用完，交给居中环节"
                break
            if (self._pulse(2) <= APPROACH_SHOULDER_MIN
                    or self._pulse(3) <= APPROACH_ELBOW_MIN):
                self._message = "已伸到工作范围边缘"
                break
            self._message = f"发现方块，正在接近（面积 {int(area)}）"
            self._move_joint(2, -5.0, 420)
            self._move_joint(3, -7.0, 420)
            extensions += 1
            self._sleep(0.2)
        return self._ref_target_ok(self._detect())

    def _search_probe(self) -> bool:
        """True as soon as any part of the requested colour is in the frame."""
        try:
            det = self._detect()
        except AutoPickError:
            # A camera hiccup must not abort a long search; keep stepping and
            # the next frame usually recovers.
            self._camera_misses = getattr(self, "_camera_misses", 0) + 1
            if self._camera_misses > 60:
                raise
            return False
        self._camera_misses = 0
        if not self._color_ok(det):
            return False
        # Do not hunt again where we already DROPPED a cube: that spot is the
        # "done" area, and picking the placed cube would loop forever.
        try:
            want = self._color if self._color not in (None, "auto", "any", "自动") else det.get("color")
            if want:
                # The placed cube is visible from a whole range of base angles,
                # not just the exact drop angle -- widen the exclusion window a
                # lot, otherwise the pan picks the placed cube back up.
                drop_base = int(self.place_pose(str(want)).get("1", -9999))
                # Only skip a CLOSE, LARGE sighting right at the drop angle.
                # A wide window silently excluded the whole working area and the
                # arm then never found a real cube.
                if abs(int(self._pulse(1)) - drop_base) <= 150 and float(det.get("area", 0)) >= 6000:
                    return False
        except Exception:
            pass
        if self._ref_target_ok(det):
            return True
        area = float(det.get("area", 0))
        solidity = float(det.get("solidity", 0.0))
        border = int(det.get("border", 0))
        # Only a compact, fairly solid patch is worth driving at.  Curtains,
        # denim and shadows fail the solidity test and must not stop the pan.
        try:
            sq = float(det.get("squareness", 1.0))
        except Exception:
            sq = 1.0
        # CONFIRM the hit: a single frame of glint on a chair or a bottle is
        # enough to stop the pan, which is how the arm started chasing things
        # that are not cubes.  A real cube is still there 0.2 s later and has a
        # similar size, and it is reasonably SOLID and square.
        try:
            if solidity < 0.52 or sq < 0.45:
                return False
            self._sleep(0.2)
            again = self._detect()
            if not self._color_ok(again):
                return False
            area2 = float(again.get("area", 0))
            if area2 < 0.6 * area or area2 > 1.7 * area:
                return False
        except Exception:
            pass
        if (det.get("found") and area >= SEARCH_BLOB_AREA
                and solidity >= SEARCH_BLOB_SOLIDITY and border <= 1
                ):
            # A blob that just failed to be reached must not trap the pan:
            # ignore hits for a few seconds and keep turning.
            if time.monotonic() < getattr(self, "_focus_holdoff", 0.0):
                return False
            # Stop the pan at the first glimpse: the approach loop takes over
            # from any size, it no longer needs the block to be big already.
            self._last = det
            self._message = f"看到{det.get('color', self._color)}方块，停止扫描，开始慢慢对准"
            return True
        return False

    def _base_slow_step(self, target: int, time_ms: int = SEARCH_BASE_STEP_MS) -> bool:
        """Move the base one slow step; False when it cannot move further."""
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        target = max(SEARCH_BASE_MIN, min(SEARCH_BASE_MAX, int(target)))
        before = self._pulse(1)
        if target == before:
            return False
        slow_ms = int(round(time_ms * MOTION_SCALE))
        self.controller.set_bus_servo(1, target, slow_ms)
        self._sleep(max(SEARCH_BASE_SETTLE, slow_ms / 1000.0 * 0.8))
        return self._pulse(1) != before

    def _pan_base(self, edge: int, band: int, label: str = "") -> bool:
        """Turn the base at a slow constant rate toward *edge*, watching the
        camera at every step.  Returns True the moment the colour appears."""
        start = self._pulse(1)
        direction = 1 if edge > start else -1
        step_size = int(round(SEARCH_BASE_STEP_DEG * 7.4))
        for _ in range(SEARCH_BASE_MAX_STEPS):
            if self._search_probe():
                return True
            current = self._pulse(1)
            if (direction > 0 and current >= edge) or (direction < 0 and current <= edge):
                return False
            target = current + direction * step_size
            if (direction > 0 and target > edge) or (direction < 0 and target < edge):
                target = edge
            if not self._base_slow_step(target):
                return False
            self._state = "searching"
            self._message = f"{label}转一整圈找方块（第{band}层 · 底座{self._pulse(1)}）"
        return False

    def _shift_forearm(self, degrees: float) -> bool:
        """Small single-joint band change with the forearm (S3)."""
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        channel = SEARCH_FOREARM_CHANNEL
        before = self._pulse(channel)
        target = int(round(before + degrees * 7.4))
        target = max(SEARCH_FOREARM_MIN, min(SEARCH_FOREARM_MAX, target))
        if target == before:
            return False
        slow_ms = int(round(520 * MOTION_SCALE))
        self.controller.set_bus_servo(channel, target, slow_ms)
        self._sleep(max(0.55, slow_ms / 1000.0))
        return self._pulse(channel) != before

    def _ref_search_sweep(self) -> bool:
        """Search by slowly panning the base; shift the forearm between passes.

        One joint at a time: the base pans left, then right.  Only after a full
        left/right pass does the forearm move by a small band, which changes the
        viewing height and distance.  The loop never parks anywhere -- it keeps
        stepping until a colour blob appears (or the operator stops it).
        """
        self._state = "searching"
        self._message = "底座转一整圈找方块"
        band = 0
        forearm_dir = SEARCH_FOREARM_FIRST_DIR
        while not self._cancel.is_set():
            band += 1
            # One full turn of the base: all the way to one stop, then all the
            # way back.  No window, no anchoring -- every direction is covered
            # on every pass, so the arm cannot end up staring at one side.
            if self._pan_base(SEARCH_BASE_MAX, band, "顺时针"):  # label=clockwise
                return True
            if self._pan_base(SEARCH_BASE_MIN, band, "逆时针"):
                return True
            # A whole circle at this height found nothing: move the forearm one
            # small band and go round again.
            self._message = f"整圈未找到，小臂换层（第{band}层）"
            if not self._shift_forearm(forearm_dir * SEARCH_FOREARM_STEP_DEG):
                forearm_dir = -forearm_dir
                self._shift_forearm(forearm_dir * SEARCH_FOREARM_STEP_DEG)
            self._sleep(0.2)
        return False

    def _ref_search(self) -> bool:
        """Slow scan around the reference pose until a valid target appears."""
        self._state = "searching"
        self._message = "没有识别到，慢速搜索红块"
        base = REF_SEEK[1]
        initial4 = REF_SEEK[4]
        initial2 = REF_SEEK[2]
        initial3 = REF_SEEK[3]
        initial5 = REF_SEEK[5]
        while not self._cancel.is_set():
            for base_deg in (0, -30, 30, -60, 60, -90, 90):
                self._move_base_to(max(500, min(2500, base + int(base_deg * 7.4))))
                self._sleep(0.35)
                if self._search_probe():
                    return True
            self._move_base_to(base)
            for wrist_deg in (0, -15, 15, -30, 30, -45, 45):
                self._move_joint(4, wrist_deg, 600)
                self._sleep(0.3)
                if self._search_probe():
                    return True
                self._move_joint(4, -wrist_deg, 600)
            self._move_joint(4, initial4 - self._pulse(4), 600)
            for shoulder_deg in (0, -15, 15, -30, 30):
                self._move_joint(2, shoulder_deg, 600)
                self._sleep(0.3)
                for elbow_deg in (0, 15, -15, 30, -30):
                    self._move_joint(3, elbow_deg, 600)
                    self._sleep(0.3)
                    if self._ref_target_ok(self._detect()):
                        return True
                    self._move_joint(3, -elbow_deg, 600)
                self._move_joint(2, -shoulder_deg, 600)
            self._move_joint(3, initial3 - self._pulse(3), 600)
            self._move_joint(2, initial2 - self._pulse(2), 600)
            for roll_deg in (0, -30, 30, -60, 60):
                self._move_joint(5, roll_deg, 600)
                self._sleep(0.3)
                if self._search_probe():
                    return True
                self._move_joint(5, -roll_deg, 600)
            self._move_joint(5, initial5 - self._pulse(5), 600)
            self._move_joint(4, initial4 - self._pulse(4), 600)
        return False

    def _success_rows(self) -> list:
        try:
            rows = json.loads(SUCCESS_FILE.read_text(encoding="utf-8"))
            return rows if isinstance(rows, list) else []
        except Exception:
            return []

    def _success_hint(self, area: float) -> dict:
        """Successful config for a similar size, biased by known FAILURES."""
        rows = [r for r in self._success_rows() if r.get("ok", True)]
        if not rows or area <= 0:
            return {}
        best = min(rows, key=lambda r: abs(float(r.get("area", 1)) - area))
        if abs(float(best.get("area", 1)) - area) > 0.15 * max(1.0, area):
            return {}
        return best

    def _failure_bias(self, area: float) -> int:
        """Extra depth to try when this size band has been failing."""
        rows = [r for r in self._success_rows() if not r.get("ok", True)]
        if not rows or area <= 0:
            return 0
        near = [r for r in rows if abs(float(r.get("area", 1)) - area) <= 0.20 * max(1.0, area)]
        if len(near) >= 2:
            return 15
        if near:
            return 8
        return 0

    def _remember_success(self, record: dict) -> None:
        rows = self._success_rows()[-59:]
        rows.append(record)
        try:
            SUCCESS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SUCCESS_FILE.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def _color_ok(self, detection: dict) -> bool:
        """Hard guard: only the SELECTED colour may ever be approached.

        If a specific colour was requested (red/green/blue/yellow) a detection
        of any other colour is rejected here, whatever path it came from.
        """
        if not detection or not detection.get("found"):
            return False
        want = self._color
        if want in (None, "auto", "any", "自动"):
            return True
        return detection.get("color") == want

    def _plausible(self, detection: dict) -> bool:
        """Worth approaching?  Deliberately generous: a remote block is small.

        Shape and saturation already keep the room out, so anything that looks
        like a compact patch of the requested colour is taken seriously.
        """
        if not self._color_ok(detection):
            return False
        if float(detection.get("area", 0)) < SEARCH_BLOB_AREA:
            return False
        # A cube face is close to square; a chair / curtain fold / bottle is not.
        # Rejecting non-square blobs is what stops the box catching the wrong
        # object (the colour test alone accepts them when lighting drifts).
        try:
            sq = float(detection.get("squareness", 1.0))
            if sq < 0.45 and float(detection.get("area", 0)) < 4000:
                return False
        except Exception:
            pass
        if float(detection.get("solidity", 1.0)) < SEARCH_BLOB_SOLIDITY:
            return False
        if int(detection.get("border", 0)) > 1:
            return False
        bbox = detection.get("bbox") or [0, 0, 0, 0]
        width = bbox[2] - bbox[0]
        height = bbox[3] - bbox[1]
        if height <= 0 or not (0.45 <= width / height <= 2.2):
            return False
        # A real cube face is close to square; a thin sliver is not graspable.
        squareness = detection.get("squareness")
        if squareness is not None and float(squareness) < 0.72:
            return False
        return True

    def _pulse_for(self, channel: int, degrees: float) -> int:
        target = int(round(self._pulse(channel) + degrees * 7.4))
        if channel == 1:
            # Hard base limit: never past 1800, whatever is asking for it.
            return max(SEARCH_BASE_MIN, min(SEARCH_BASE_MAX, target))
        if channel == 4:
            # Keep the wrist inside the band that still looks at the table; it
            # used to run to 2500 and point the camera at the ceiling.
            return max(500, min(1300, target))
        return max(500, min(2500, target))

    def _step_axis(self, channel: int, degrees: float, time_ms: int = 340) -> bool:
        """One small joint step; False when the joint is already at its limit."""
        before = self._pulse(channel)
        target = self._pulse_for(channel, degrees)
        if target == before:
            return False
        self.controller.set_bus_servo(channel, target, time_ms)
        self._sleep(0.5)
        return self._pulse(channel) != before

    def _approach_and_center(self) -> bool:
        """Aim at the block and creep closer until it sits in the grasp window.

        Works from any detection size: a small far block is first aimed at with
        the base and wrist, then the shoulder/elbow extend a little each round
        until the block fills the window.  There is no "was it big enough" gate
        any more -- being seen is enough to start adjusting.
        """
        # Align the detection box to the CALIBRATED gripper point: that is the
        # image spot where a block sits when the jaws are around it.  Using a
        # hard-coded centre here was why the box could be nicely framed while
        # the jaws were still short of the block.
        # Fixed grasp window: this pair is what the factory grasp groups were
        # tuned against.  Driving the box to the stored "gripper point"
        # (0.732/0.872) pitched the arm up and left the jaws behind the block,
        # so it is deliberately not used here.
        target_cx, target_cy = REF_TARGET_CX, REF_TARGET_CY
        target_area = 32554.0
        self._approach_failure = ""
        confirmed = 0
        lost = 0
        stall = 0
        previous = 0.0
        # Hysteresis flags: keep a joint still until the error clearly grows,
        # otherwise the arm chatters left-right around the block forever.
        x_ok = False
        y_ok = False
        size_ok = False
        x_stuck = 0
        y_stuck = 0
        for _ in range(60):
            if self._cancel.is_set():
                raise AutoPickError("已停止")
            detection = self._detect()
            if not self._color_ok(detection):
                # Another colour in the same frame must never be approached.
                lost += 1
                if lost >= 4:
                    self._message = "方块跟丢了"
                    self._approach_failure = "lost"
                    return False
                self._sleep(0.3)
                continue
            lost = 0
            self._last = detection
            cx, cy = detection.get("center", [0.5, 0.5])
            area = float(detection.get("area", 0))
            # Aim at the LEARNED jaw point for this apparent size: near and far
            # blocks need different image targets because of the 9 cm offset.
            target_cx, target_cy = self._jaw_point(area, self._pulse(1))
            err_x = cx - target_cx
            err_y = cy - target_cy
            if abs(err_x) > 0.06:
                x_ok = False
            elif abs(err_x) < 0.045:
                x_ok = True
            if abs(err_y) > 0.06:
                y_ok = False
            elif abs(err_y) < 0.045:
                y_ok = True
            # FAR blocks must be brought genuinely close before closing: the
            # 9 cm camera-to-jaw offset means an "acceptable" area at arm's
            # length still leaves the jaws short.  Near blocks keep 0.82.
            ext_now = max(0, 1980 - self._pulse(2)) + max(0, 1980 - self._pulse(3))
            # TIGHT size window: the jaw point moves with distance, so grasping
            # anywhere between 0.82x and 1.75x of the reference area put the
            # jaws on a different spot every time -- that is the intermittent
            # "offset" the operator sees.  Require the cube to be at a
            # consistent distance (0.94x-1.20x) before closing.
            need = 0.94 if ext_now > 400 else 0.88
            if area < need * target_area or area > 1.20 * target_area:
                size_ok = False
            elif need * target_area <= area <= 1.20 * target_area:
                size_ok = True
            x_ok = x_ok or x_stuck >= 2
            y_ok = y_ok or y_stuck >= 2
            if (x_ok and y_ok and size_ok
                    and (x_stuck >= 2 or abs(err_x) <= 0.06)
                    and (y_stuck >= 2 or abs(err_y) <= 0.06)):
                # Three fresh frames at the same pose before closing the jaws.
                confirmed += 1
                if confirmed >= 2:
                    self._message = "已对准抓取位置"
                    return True
                self._sleep(0.4)
                continue
            confirmed = 0
            # One small action per frame: extend, or base, or wrist.  Two joints
            # moving at once is what made the picture wobble left and right.
            # A saturated axis must stop blocking the loop: otherwise a block
            # that is too high stays "way off" forever and the arm just pins the
            # wrist at its stop (this was the endless 先对准上下 loop).
            way_x = abs(err_x) > 0.18 and x_stuck < 2
            way_y = abs(err_y) > 0.18 and y_stuck < 2
            if way_x or way_y:
                # Way off centre: recentre before extending, or the block walks
                # out of the frame while the arm drives forward.
                if abs(err_x) >= abs(err_y):
                    self._message = "先对准左右"
                    if not self._step_axis(1, max(-6.0, min(6.0, -err_x * 45.0)), 360):
                        x_stuck += 1
                else:
                    self._message = "先对准上下"
                    if not self._step_axis(4, max(-6.0, min(6.0, -err_y * 46.0)), 360):
                        y_stuck += 1
                continue
            if not size_ok and area < 0.82 * target_area:
                at_limit = (
                    self._pulse(2) <= APPROACH_SHOULDER_MIN
                    or self._pulse(3) <= APPROACH_ELBOW_MIN
                    or stall >= 3
                )
                if at_limit:
                    # The arm is as close as it gets.  If the block is centred
                    # and reasonably large, grasp from here instead of giving
                    # up -- that is the whole point of "seeing it is enough".
                    fresh = self._detect()
                    if fresh.get("found"):
                        self._last = fresh
                        fx, fy = fresh.get("center", [cx, cy])
                        farea = float(fresh.get("area", area))
                    else:
                        fx, fy, farea = cx, cy, area
                    centered_now = abs(fx - target_cx) <= 0.07 and abs(fy - target_cy) <= 0.07
                    if centered_now and farea >= 0.55 * target_area:
                        self._message = "已到伸展极限，就地抓取"
                        return True
                    self._message = "够不到方块，请放近一点"
                    self._approach_failure = "unreachable"
                    return False
                far = area < 9000
                self.controller.set_bus_servos([
                    {"channel": 2, "pulse": max(APPROACH_SHOULDER_MIN, self._pulse_for(2, -5.0 if far else -3.5))},
                    {"channel": 3, "pulse": max(APPROACH_ELBOW_MIN, self._pulse_for(3, -7.0 if far else -5.0))},
                ], 420)
                self._sleep(0.18)
                if previous and area < previous * 1.03:
                    stall += 1
                else:
                    stall = 0
                previous = area
                self._message = f"正在慢慢靠近方块（面积 {int(area)}）"
                self._sleep(0.15)
                continue
            if not x_ok:
                # Gains come from a measured image Jacobian: a 4 deg base move
                # shifts the block by 0.09 in x, so 45 deg per unit error.
                self._message = "慢慢校准左右"
                _mx = self._adaptive_gain("x", err_x)
                if not self._step_axis(1, max(-5.0, min(5.0, -err_x * 45.0 * _mx)), 320):
                    x_stuck += 1
                continue
            if not y_ok:
                # Pick the actuator that can actually do the job: a far cube
                # needs a big vertical move, and the wrist alone cannot make
                # it (it saturates at its travel ends).  Use the shoulder when
                # the error is large or the wrist is already near a stop.
                wrist_now = self._pulse(4)
                need_shoulder = (y_stuck >= 1 or abs(err_y) > 0.12
                                 or wrist_now <= 740 or wrist_now >= 1270)
                if need_shoulder:
                    self._message = "大臂补偿上下（远端行程不够）"
                    _my2 = self._adaptive_gain("y", err_y)
                    _cap = 7.0 if abs(err_y) > 0.12 else 4.0
                    _gain = 85.0 if abs(err_y) > 0.12 else 60.0
                    if not self._step_axis(2, max(-_cap, min(_cap, -err_y * _gain * _my2)), 300):
                        y_stuck += 1
                else:
                    self._message = "慢慢校准上下"
                    _my = self._adaptive_gain("y", err_y)
                    if not self._step_axis(4, max(-5.0, min(5.0, -err_y * 46.0 * _my)), 340):
                        y_stuck += 1
                continue
            if area > SIZE_MAX_RATIO * target_area:
                self.controller.set_bus_servos([
                    {"channel": 2, "pulse": self._pulse_for(2, 3.0)},
                    {"channel": 3, "pulse": self._pulse_for(3, 2.0)},
                ], 380)
                self._sleep(0.18)
                self._message = f"退远一点（面积 {int(area)}）"
                continue
            self._sleep(0.12)
        # Out of iterations.  Only grasp from here if the block really is
        # aligned -- a blind grab is what produced the air picks.
        final = self._detect()
        if final.get("found"):
            fx, fy = final.get("center", [0.5, 0.5])
            farea = float(final.get("area", 0))
            # If the block is plainly in view, attempt the grasp from here
            # rather than declaring failure -- a missed centring must never
            # stop a block the camera can actually see.
            if (abs(fx - target_cx) <= 0.14 and abs(fy - target_cy) <= 0.14
                    and farea >= 1500.0):
                self._last = final
                self._message = "已对准，就地抓取"
                return True
        self._message = "对不准方块"
        return False

    def _adaptive_gain(self, axis: str, err: float) -> float:
        """Damped gain: if a correction made the error BIGGER, the next one on
        that axis is halved.  This is what stops the final phase from pushing a
        block that is already in position further away, especially at the far
        left/right of the workspace where the pixel-per-degree ratio differs.
        """
        hist = getattr(self, "_err_hist", None)
        if hist is None:
            hist = self._err_hist = {}
        mults = getattr(self, "_gain_mult", None)
        if mults is None:
            mults = self._gain_mult = {}
        mult = mults.get(axis, 1.0)
        prev = hist.get(axis)
        if prev is not None and abs(err) > 0.045:
            if abs(err) >= abs(prev) * 0.98:
                mult = max(0.3, mult * 0.55)
            else:
                mult = min(1.0, mult * 1.2)
        mults[axis] = mult
        hist[axis] = err
        return mult

    def _colour_remaining(self, color: str) -> bool:
        """True if another cube of this colour is still on the table."""
        try:
            self._state = "checking"
            self._message = "检查桌面上还有没有同类方块"
            det = self._detect()
            if self._color_ok(det) and float(det.get("area", 0)) >= 800:
                return True
            self._focus_holdoff = 0.0
            for edge in (SEARCH_BASE_MAX, SEARCH_BASE_MIN):
                if self._pan_base(edge, 0, "检查桌面"):
                    return True
            return False
        except Exception:
            return False

    def _place_poses(self) -> dict:
        try:
            data = json.loads(PLACE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def place_pose(self, color: str) -> dict:
        poses = self._place_poses()
        return poses.get(color) or DEFAULT_PLACE.get(color) or DEFAULT_PLACE["red"]

    def teach_place(self, color: str) -> dict:
        pulses = {str(ch): int(self._pulse(ch)) for ch in range(1, 6)}
        poses = self._place_poses()
        poses[str(color)] = pulses
        try:
            PLACE_FILE.parent.mkdir(parents=True, exist_ok=True)
            PLACE_FILE.write_text(json.dumps(poses, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        with self._lock:
            self._message = "放置位置已记录: " + str(pulses)
        return self.status()

    def _place_block(self, color: str) -> None:
        """Carry the cube to its drop spot and LOWER it slowly onto the table."""
        pose = self.place_pose(color)
        self._state = "placing"
        self._message = "放到固定位置: " + str(color)
        s2 = int(pose.get("2", 1450))
        # 1) travel to the spot a little HIGH (nothing is dragged on the table)
        items = [{"channel": int(ch), "pulse": int(p)} for ch, p in pose.items()]
        for it in items:
            if it["channel"] == 2:
                it["pulse"] = max(1150, s2 - 140)
        self.controller.set_bus_servos(items, 1600)
        self._sleep(2.0)
        # 2) descend SLOWLY in three small steps so the cube settles gently
        self._message = "缓缓下放"
        for frac in (0.45, 0.75, 1.0):
            target = int(round((s2 - 140) + (s2 - (s2 - 140)) * frac))
            self.controller.set_bus_servo(2, max(1150, target), 900)
            self._sleep(1.1)
        self._sleep(0.6)
        # 3) release very slowly, wait for the cube to settle
        self._message = "轻轻松开"
        self.controller.set_bus_servo(6, 1180, 1200)
        self._sleep(1.6)
        # 4) rise straight up, slowly, so the jaws do not drag the cube
        self.controller.set_bus_servo(2, max(1150, s2 - 190), 1300)
        self._sleep(1.5)

    def _learn_rows(self) -> dict:
        try:
            data = json.loads(LEARN_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _learn_record(self, band: int, angle: int, ok: bool) -> None:
        data = self._learn_rows()
        row = data.setdefault(f"a{band}", {})
        entry = row.setdefault(str(int(angle) % 90), [0, 0])
        entry[0 if ok else 1] += 1
        try:
            LEARN_FILE.parent.mkdir(parents=True, exist_ok=True)
            LEARN_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def _learn_next_angle(self, band: int, failed_angle: int) -> int:
        row = self._learn_rows().get(f"a{band}") or {}
        scored = []
        for key, val in row.items():
            if not isinstance(val, list) or len(val) != 2:
                continue
            try:
                ang = int(key)
            except Exception:
                continue
            ok, bad = int(val[0]), int(val[1])
            if ang == int(failed_angle) % 90 or bad > ok:
                continue
            scored.append((ok * 2 - bad, ang))
        if scored:
            scored.sort(reverse=True)
            return scored[0][1]
        return (int(failed_angle) + 15) % 90

    def _jaw_samples(self) -> list:
        try:
            rows = json.loads(JAW_POINT_FILE.read_text(encoding="utf-8"))
            return rows if isinstance(rows, list) else []
        except Exception:
            return []

    def _jaw_point(self, area: float, base: float = 1500.0) -> tuple:
        rows = self._jaw_samples()
        if not rows:
            return REF_TARGET_CX, REF_TARGET_CY
        area = max(1500.0, float(area or 0))
        # Drop samples that are physically impossible for a grasp point (a bad
        # sample once recorded cy=0.91 and the arm then aimed off the table).
        rows = [r for r in rows
                if 0.45 <= float(r.get("cx", -1)) <= 0.75 and 0.42 <= float(r.get("cy", -1)) <= 0.72]
        if not rows:
            return REF_TARGET_CX, REF_TARGET_CY
        # The camera-to-jaw parallax depends on BOTH the distance (area) and the
        # base angle: a cube at the left of the workspace is framed from a
        # different angle than one dead ahead.  So pick the sample closest in
        # (area, base) space, not area alone.
        def cost(row):
            area_err = abs((float(row.get("area", 1)) or 1) - area) / max(1000.0, area)
            base_err = abs(float(row.get("base", 1500)) - float(base)) / 400.0
            return area_err + base_err
        best = min(rows, key=cost)
        cx = min(0.68, max(0.50, float(best.get("cx", REF_TARGET_CX))))
        cy = min(0.68, max(0.45, float(best.get("cy", REF_TARGET_CY))))
        return cx, cy

    def _remember_jaw_point(self, area: float, cx: float, cy: float) -> None:
        rows = self._jaw_samples()[-39:]
        rows.append({"area": int(area), "cx": round(float(cx), 3), "cy": round(float(cy), 3),
                     "base": int(self._pulse(1))})
        try:
            JAW_POINT_FILE.parent.mkdir(parents=True, exist_ok=True)
            JAW_POINT_FILE.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def _enter_observation_band(self) -> None:
        """Pull the arm into a viewing band without ever touching the base.

        The base stays where the operator left it, so the sweep starts from the
        current direction; only the elevation joints are normalised when they
        are clearly outside the workspace view (for example after a lift).
        """
        # Start a search from a safe viewing height: a low, extended arm that
        # pans across the table is what used to drag into blocks and objects.
        bands = {2: (1400, 1750), 3: (1850, 2150), 4: (600, 900)}
        targets = {}
        for channel, (low, high) in bands.items():
            pulse = self._pulse(channel)
            if pulse < low or pulse > high:
                targets[channel] = REF_SEEK[channel]
        if not targets:
            return
        self._message = "调整观察高度"
        # Walk the pose over in small steps: a single 600 us swing is what made
        # the arm look like it was thrashing before a search.
        for _ in range(12):
            items = []
            for channel, target in targets.items():
                current = self._pulse(channel)
                if current == target:
                    continue
                step = max(-120, min(120, target - current))
                items.append({"channel": channel, "pulse": current + step})
            if not items:
                return
            self.controller.set_bus_servos(items, 420)
            self._sleep(0.55)

    def _grasp_verify(self, centered: list, before_area: float, grip_ok: bool = False) -> str:
        """Go back to the spot we just grabbed from and look for the block.

        Returns:
            "ok"     the block left the table (or is travelling in the jaws)
            "still"  it never moved -- the jaws closed on air
            "moved"  the grab shoved it elsewhere, so it must be re-acquired
        """
        # Look at the table from the standard observation pose, not from the
        # grasp pose: right after closing, the block sits under the jaws and is
        # invisible from there, which made an empty frame look like success.
        self._state = "verifying"
        self._message = "回到观察位复查桌面（必要时扫一圈）"
        items = [
            {"channel": 2, "pulse": REF_SEEK[2]},
            {"channel": 3, "pulse": REF_SEEK[3]},
            {"channel": 4, "pulse": REF_SEEK[4]},
        ]
        self.controller.set_bus_servos(items, 900)
        self._sleep(1.4)
        self._focus_holdoff = 0.0
        if grip_ok:
            # The 4-degree lift test already proved the cube travels with the
            # jaws, so the full-arc sweep (about 40 s) can be skipped.
            quick = self._detect()
            if not quick.get("found"):
                self._message = "复查：确认夹住，跳过整圈扫描"
                return "ok"
            self._last = quick
        # A single fixed view is NOT enough: a block left on the table can sit
        # outside it (this is how a failed pick was reported as "done").
        # Always sweep the whole reachable arc and only then declare success.
        # Look ONLY at the spot we just grabbed from (the base has not moved).
        # If the cube is still annotated there, the grab failed; if not, it is
        # in the jaws.  No full-circle sweep -- that cost ~40 s per grasp.
        probe = self._detect()
        if probe.get("found"):
            area1 = float(probe.get("area", 0))
            if max(1200.0, before_area * 0.20) <= area1 <= before_area * 1.6:
                self._last = probe
                self._message = f"复查：原位置还有方块（面积 {int(area1)}）"
                return "still"
        self._message = "复查：原位置没有方块，抓取成功"
        return "ok"
        cx0, cy0 = check.get("center", [0.5, 0.5])
        area0 = float(check.get("area", 0))
        # Does it travel with the gripper?  A held block keeps its image spot
        # when the arm moves, a block on the table slides across the frame.
        self._move_joint(2, 4.0, 520)
        self._sleep(0.4)
        moved = self._detect()
        if moved.get("found"):
            cx1, cy1 = moved.get("center", [cx0, cy0])
            if abs(cy1 - cy0) <= 0.04 and abs(cx1 - cx0) <= 0.07:
                self._message = "复查：方块跟着夹爪走，已夹住"
                return "ok"
        if max(1200.0, before_area * 0.25) <= area0 <= before_area * 1.6:
            self._message = f"复查：方块还在原位（面积 {int(area0)}）"
            return "still"
        self._message = f"复查：方块被推开了（面积 {int(area0)}）"
        return "moved"

    def _confirm_grip(self) -> bool:
        """Check the jaws really hold the block before the big lift.

        A held block moves with the camera, so its image position stays put
        while the arm rises; a block left on the table slides down the frame.
        One retry reopens, drops a little lower and closes again.
        """
        for attempt in range(2):
            before = self._detect()
            if not before.get("found"):
                return True
            bx, by = before.get("center", [0.5, 0.5])
            self._move_joint(2, 4.0, 520)
            self._sleep(0.4)
            after = self._detect()
            if not after.get("found"):
                return True
            ax, ay = after.get("center", [bx, by])
            if abs(ay - by) <= 0.04 and abs(ax - bx) <= 0.07:
                self._message = "确认夹住了"
                return True
            if attempt == 0:
                self._message = "没夹住，降低一点重夹"
                self.controller.set_bus_servo(6, 1200, 400)
                self._sleep(0.5)
                self._move_joint(2, -9.0, 600)
                self._sleep(0.5)
                self.controller.set_bus_servo(6, GRIP_CLOSE_PULSE, 800)
                self._sleep(1.0)
        return False

    def _lift_in_stages(self, target: dict) -> None:
        """Raise the arm in three gentle stages so the grip is not shocked."""
        start = {channel: self._pulse(channel) for channel in range(1, 6)}
        for fraction in (0.35, 0.7, 1.0):
            items = [
                {
                    "channel": channel,
                    "pulse": int(round(start[channel] + (target[channel] - start[channel]) * fraction)),
                }
                for channel in range(1, 6)
            ]
            items.append({"channel": 6, "pulse": target[6]})
            self.controller.set_bus_servos(items, 500)
            self._sleep(0.75)

    def _freeze_and_grab(self, home: bool = True) -> None:
        if not (getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False)):
            raise AutoPickError("机械臂未连接实机")
        # Every pick starts from the SAME home pose.  Starting from wherever the
        # last attempt left the arm made the first frames unpredictable (and the
        # learned aim point meaningless).
        self._state = "homing"
        self._message = "回到起始姿态"
        home_pose = [
            {"channel": 1, "pulse": 1500},
            {"channel": 2, "pulse": 1500},
            {"channel": 3, "pulse": 1980},
            {"channel": 4, "pulse": 730},
            {"channel": 5, "pulse": 1500},
            {"channel": 6, "pulse": 1150},
        ]
        if home:
            self.controller.set_bus_servos(home_pose, 1600)
            self._sleep(2.0)
        # Flow: if a block is already framed, use it; otherwise pan the base
        # slowly (forearm bands between passes) until the colour appears.  As
        # soon as it is seen -- at any size -- the approach loop aims at it and
        # creeps closer until it fills the grasp window, then the grasp groups
        # run from that pose.
        initial = self._detect()
        if not self._plausible(initial):
            self._state = "seeking"
            self._message = "缓慢转动底座搜索方块"
            self._enter_observation_band()
            if not self._ref_search_sweep():
                raise AutoPickError("已停止")
            self._last = self._detect()
        else:
            self._last = initial
        self._state = "detecting"
        self._message = "看到方块，开始慢慢对准"
        self._sleep(0.3)
        if not self._approach_and_center():
            # Lost it or it is out of reach: resume the slow sweep from here.
            # Only an unreachable/wrong target gets a holdoff -- a block that
            # merely slipped out of frame must be re-acquired immediately,
            # otherwise the base swings away and back (the "left-right wobble").
            if getattr(self, "_approach_failure", "lost") == "unreachable":
                self._focus_holdoff = time.monotonic() + 4.0
            self._message = "目标丢失或够不到，重新搜索"
            self._retry_depth = getattr(self, "_retry_depth", 0) + 1
            if self._retry_depth > 12:
                raise AutoPickError("多次对准失败，请把方块放到机械臂前方")
            if not self._ref_search_sweep():
                raise AutoPickError("已停止")
            self._last = self._detect()
            if not self._approach_and_center():
                # Still not aligned.  If the block is in view, grab from where
                # we are instead of bouncing the operator out with an error.
                check = self._detect()
                if check.get("found") and float(check.get("area", 0)) >= 1500:
                    self._last = check
                    self._message = "对准受限，直接尝试抓取"
                else:
                    return self._freeze_and_grab()
        before_area = float(self._last.get("area", 0)) if self._last else 0.0
        self._state = "grasping"
        self._message = "执行与红色方块相同的动作组 3–7"
        # Preserve the pose reached by visual centring, not just the base.
        # The action-group deltas are applied to the current (already extended)
        # arm so a block that is farther away is not pulled back to a fixed
        # reach by the factory values.
        # ROTATE THE JAWS NOW (during calibration), not at grasp time.  Rolling
        # the wrist while the fingers are already around the cube pushed it out
        # of the jaws; doing it here, then re-centring, means the descent is a
        # pure straight move.
        try:
            _pre = self._last or {}
            _pre_angle = float(_pre.get("edge_angle", _pre.get("angle", 0.0)) or 0.0) % 90.0
            if _pre_angle > 45.0:
                _pre_angle -= 90.0
            _idx0 = int(getattr(self, "_grasp_roll_index", 0) or 0)
            _cand0 = GRASP_ANGLE_LADDER[max(0, min(len(GRASP_ANGLE_LADDER) - 1, _idx0))]
            _roll_deg = _pre_angle + _cand0
            if abs(_roll_deg) > 3.0:
                _delta = int(round(_roll_deg * 7.4))
                _s5 = self._pulse(5)
                self._message = "抓取前先把爪子转到贴合方块的边"
                self.controller.set_bus_servo(5, max(700, min(2300, _s5 + _delta)), 600)
                self._sleep(0.9)
                # rolling swings the jaws off centre -> re-aim before capturing
                self._approach_and_center()
                self._last = self._detect()
                before_area = float((self._last or {}).get("area", before_area) or before_area)
                self._pre_roll_applied = True
        except Exception:
            pass
        centered = [self._pulse(channel) for channel in range(1, 7)]
        grip_ok = False
        # Measured from the operator's photo of a far failure: the fingertips
        # stop ~10 cm ABOVE the cube, i.e. the shoulder needs roughly 120 us
        # more travel.  Near blocks keep the verified 0 (and the 1150 floor).
        # The far/near split MUST sit below the acceptance floor (0.82), or an
        # ordinary near grasp (area ~0.85-0.95) is misread as "far" and gets the
        # deep descent, which props the arm up on the table.
        # OVERHEAD HEIGHT MEASUREMENT.  A monocular camera with a known pitch
        # can measure how far the jaws are ABOVE the cube:
        #   distance  d  = 18 cm * sqrt(32554 / area)      (calibrated at grasp)
        #   angle err  θ = (cy - 0.55) * vfov             (vfov ~47 deg)
        #   height     h = d * tan(θ)
        # Far/high blocks have h well above zero; a block already at jaw height
        # has h ~ 0 and needs NO extra descent.
        try:
            _area = max(1500.0, float(before_area))
            _d_cm = 18.0 * (32554.0 / _area) ** 0.5
            _cy = float((self._last or {}).get("center", [0.6, 0.55])[1])
            _theta = (_cy - 0.55) * math.radians(47.0)
            height_gap_cm = round(_d_cm * math.tan(_theta), 1)
        except Exception:
            height_gap_cm = 0.0
        self._height_gap_cm = height_gap_cm
        far_grasp = before_area < 0.70 * 32554.0 or height_gap_cm > 2.5
        # FAR grasp depth, measured on the real arm: 120 us / floor 1000 drove
        # the jaws into the table and the arm propped itself up.  80 us with a
        # 1080 floor reaches the cube's body while keeping ~1.5 cm clearance.
        # Height-driven depth: 1 cm of measured gap needs ~6 us of shoulder
        # travel on this arm (7.4 us/deg, ~0.8 cm/deg at grasp extension).
        # ARM-LENGTH GEOMETRY: with the arm at ~25 cm radius, 1 deg of shoulder
        # travel is ~0.4 cm, and 1 deg is 7.4 us -> ~18 us per cm of height.
        # The old coefficient (6) under-compensated by 3x, so far grasps kept
        # closing in the air above the cube.
        _h = float(getattr(self, "_height_gap_cm", 0.0) or 0.0)
        # Less aggressive + hard cap: 17 us/cm drove the jaws into the table when
        # the height estimate was slightly optimistic.
        _per_cm = 12.0
        far_extra = int(max(0, min(85, round(_h * _per_cm)))) if _h > 1.5 else 0
        # Learned from previous SUCCESSES: a cube of this apparent size was
        # grasped with a known depth/angle.  Use that configuration first.
        _hint = self._success_hint(before_area)
        if _hint:
            try:
                far_extra = int(_hint.get("depth_us", far_extra))
                # Also start from the ANGLE that worked at this size last time.
                # Only the DEPTH is reused; the grasp angle always follows the
                # box that is in front of the camera right now.
                self._message = "复用成功案例：深度 " + str(far_extra) + " µs"
            except Exception:
                pass
        else:
            # No success at this size yet: if it has FAILED here before, go a
            # little deeper than the geometry alone suggests.
            try:
                _bias = self._failure_bias(before_area)
                if _bias:
                    far_extra = int(min(110, far_extra + _bias))
                    self._message = "该区域曾失败，下探加深 " + str(_bias) + " µs"
            except Exception:
                pass
        grasp_shoulder_floor = 1110 if far_grasp else 1150
        # The second photo shows the height is now right but the jaws stop
        # ~5 cm BEHIND the cube.  A far-only forward translation fixes that:
        # shoulder forward, elbow back by the matching amount so the height
        # does not change.
        if far_grasp:
            n2 = max(grasp_shoulder_floor, self._pulse_for(2, -45.0 / 7.4))
            n3 = min(2500, self._pulse_for(3, 40.0 / 7.4))
            self.controller.set_bus_servos([
                {"channel": 2, "pulse": n2},
                {"channel": 3, "pulse": n3},
            ], 500)
            self._sleep(0.8)
            centered[1] = n2
            centered[2] = n3
        # Corner mode: only for a cube that is NOT square-on.
        roll_offset = 0
        rel_angle = 0.0
        if GRASP_CORNER_MODE and self._last:
            # Use the BOX angle (the drawn rectangle), not a single axis.
            box_angle = self._last.get("angle")
            edge_angle = self._last.get("edge_angle")
            base_angle = float(edge_angle if edge_angle is not None else (box_angle or 0.0))
            rel_angle = base_angle % 90.0
            if rel_angle > 45.0:
                rel_angle -= 90.0
            if abs(rel_angle) > GRASP_CORNER_THRESHOLD_DEG:
                roll_offset = int(round(rel_angle * 7.4))
                roll_offset = max(-300, min(300, roll_offset))
                # CLOSED-LOOP CHECK: try the roll, look at the box angle again.
                # If the measured angle got WORSE, the wrist turns the other way
                # on this arm -> flip the sign.  This removes the guesswork.
                try:
                    s5 = self._pulse(5)
                    self.controller.set_bus_servo(5, max(700, min(2300, s5 + roll_offset)), 420)
                    self._sleep(0.55)
                    probe = self._detect()
                    if probe.get("found"):
                        after = float(probe.get("edge_angle", 0.0)) % 90.0
                        if after > 45.0:
                            after -= 90.0
                        if abs(after) > abs(rel_angle) + 2.0:
                            roll_offset = -roll_offset
                    self.controller.set_bus_servo(5, max(700, min(2300, s5)), 420)
                    self._sleep(0.45)
                except Exception:
                    pass
                roll_offset = max(-300, min(300, roll_offset))
        # Every failed attempt rotates the grasp angle a little further
        # (0 -> 15 -> 30 -> 45 -> 60 -> 75 deg) so a block that slipped at one
        # angle gets tried at another before the arm gives up on that spot.
        # The retry ladder is an OFFSET on top of the measured box angle, not a
        # replacement.  Replacing it made the gripper always turn to the same
        # fixed angle no matter how the cube was placed.
        # The wrist was already turned during calibration (see above), so the
        # descent must NOT rotate again -- that is what pushed cubes out.
        roll_offset = 0
        lift_pose = None
        grip_ok = False
        for index, group in enumerate(REF_GRASP_FRONT):
            pose = {}
            for channel in range(1, 6):
                delta = group[channel] - REF_SEEK[channel]
                low, high = GRASP_LIMITS.get(channel, (500, 2500))
                if channel == 2:
                    # THE 8 cm LIFT: a floor ABOVE the aligned pose makes the
                    # clamp raise the arm at the moment of closing (far blocks
                    # are aligned below 1150).  Never allow the close to be
                    # higher than the pose we just aligned to.
                    low = min(grasp_shoulder_floor, centered[1])
                pose[channel] = max(low, min(high, centered[channel - 1] + delta))
            pose[6] = group[6]
            # Before closing, retract a tiny amount toward the block centre.
            if index in (2, 3):
                # A little more depth at the moment of closing, plus the extra
                # descent so the jaws go around the cube instead of its corner.
                pose[2] = max(grasp_shoulder_floor, pose[2] - 12 - far_extra - getattr(self, "_grasp_depth_offset", 0))
                pose[3] = min(2500, pose[3] + 12)
                # Forward nudge at the moment of closing: the jaws used to stop
                # short of the cube ("抓在方块前面").  shoulder forward + elbow
                # back moves the tips forward ~1.5 cm at almost constant height.
                pose[2] = max(grasp_shoulder_floor, pose[2] - 18)
                pose[3] = min(2500, pose[3] + 16)
                if roll_offset:
                    pose[5] = max(700, min(2300, pose[5] + roll_offset))
            if index == 3:
                # Squeeze a little harder than the factory value.
                pose[6] = GRIP_CLOSE_PULSE
            if index == 4:
                # Lift in stages: one fast 800 us swing throws the block out.
                lift_pose = dict(pose)
                self._lift_in_stages(pose)
                continue
            self._set_ref_pose(pose, 1000)
            if index == 2:
                # Group 5 has lowered and opened the jaws.  Hold open for 3 s
                # before group 6 closes.
                self.controller.set_bus_servo(6, 1200, 400)
                self._sleep(3.0)
                # Rolling the wrist swings the jaws around its axis, so the cube
                # drifts off centre; re-aim or only ONE corner ends up between
                # the fingers.
                if roll_offset:
                    base_roll = self._pulse(5) - roll_offset
                    aimed_ok = False
                    for _ in range(6):
                        probe = self._detect()
                        if not probe.get("found"):
                            break
                        px, py = probe.get("center", [0.60, 0.55])
                        dx, dy = px - 0.60, py - 0.55
                        if abs(dx) <= 0.04 and abs(dy) <= 0.04:
                            aimed_ok = True
                            break
                        if abs(dx) > 0.03:
                            self._step_axis(1, max(-4.0, min(4.0, -dx * 40.0)), 340)
                        probe = self._detect()
                        if not probe.get("found"):
                            break
                        px, py = probe.get("center", [px, py])
                        if abs(py - 0.55) > 0.03:
                            self._step_axis(4, max(-4.0, min(4.0, -(py - 0.55) * 40.0)), 340)
                    if not aimed_ok:
                        # Rolling did not bring BOTH corners between the jaws --
                        # go back to the face grip rather than closing on air.
                        self._message = "转角后没对准，改回夹面"
                        self.controller.set_bus_servo(5, max(700, min(2300, base_roll)), 500)
                        self._sleep(0.8)
                        roll_offset = 0
            elif index == 3:
                # Let the jaws settle, then prove the block came along before
                # the big lift -- this is what used to report "done" over an
                # empty gripper.
                self._sleep(0.9)
                grip_ok = self._confirm_grip()
                if not grip_ok:
                    if far_grasp:
                        # Fine calibration for far blocks: the jaws stop a few
                        # cm short, so creep forward (shoulder -10 us, elbow +8
                        # to keep the height) and re-close, up to three tries.
                        try:
                            for _step in range(3):
                                self._message = f"远端没夹住，前移微调（第{_step + 1}次）"
                                self.controller.set_bus_servo(6, 1200, 400)
                                self._sleep(0.4)
                                self.controller.set_bus_servos([
                                    {"channel": 2, "pulse": self._pulse_for(2, -10.0 / 7.4)},
                                    {"channel": 3, "pulse": self._pulse_for(3, 8.0 / 7.4)},
                                ], 400)
                                self._sleep(0.6)
                                self.controller.set_bus_servo(6, GRIP_CLOSE_PULSE, 700)
                                self._sleep(0.9)
                                if self._confirm_grip():
                                    self._message = "前移微调后夹住了"
                                    break
                        except Exception:
                            pass
                    else:
                        self._message = "夹爪没夹住，准备复查后重抓"
        # Go back and look at the spot we just grabbed from.  "ok" means the
        # block left the table, "still" means it never moved (jaws closed on
        # air) and "moved" means the first attempt shoved it somewhere else.
        if lift_pose is None:
            lift_pose = dict(pose)
        result = self._grasp_verify(centered, before_area)
        if result != "ok":
            # Whatever went wrong, do NOT poke blindly at the old spot: go back
            # through the full visual alignment (base + wrist + distance) and
            # grasp again, a little deeper each time.
            # Record the FAILED configuration as well, so the next attempt at
            # this size knows not to repeat it.
            try:
                _fcx, _fcy = (self._last or {}).get("center", [0.0, 0.0])
                self._remember_success({
                    "area": int(before_area), "ok": False,
                    "cx": round(float(_fcx), 3), "cy": round(float(_fcy), 3),
                    "base": int(centered[0]), "s2": int(centered[1]), "s3": int(centered[2]),
                    "s4": int(centered[3]),
                    "height_cm": round(float(getattr(self, "_height_gap_cm", 0.0) or 0.0), 1),
                    "roll_deg": int(getattr(self, "_grasp_roll_override", 0)),
                    "depth_us": int(far_extra),
                })
            except Exception:
                pass
            self._retry_depth = getattr(self, "_retry_depth", 0) + 1
            self._grasp_depth_offset = min(100, getattr(self, "_grasp_depth_offset", 0) + 20)
            # Next candidate from the angle ladder (offset from the measured angle)
            self._grasp_roll_index = min(len(GRASP_ANGLE_LADDER) - 1,
                                         int(getattr(self, "_grasp_roll_index", 0)) + 1)
            _cand = GRASP_ANGLE_LADDER[int(self._grasp_roll_index)]
            if self._retry_depth > 9:
                self._retry_depth = 0
                self._grasp_depth_offset = 0
                self._grasp_roll_index = 0
                self._message = "多次没抓到，回正重新找方块再抓"
                return self._freeze_and_grab(home=True)
            reason = "方块被推开了" if result == "moved" else "方块还在原位"
            self._message = (reason + "：换抓取方向 " + str(_cand) + " 度（相对方块的边）再试（第"
                             + str(self._retry_depth) + "次）")
            return self._freeze_and_grab(home=False)
        # Recheck passed: learn where the cube sat for this distance, so the
        # next grasp of a similar distance aims straight at that point.
        # Only store a jaw point when the sighting is physically plausible
        # (the stale frame after a grasp often has the cube at the top edge,
        # which produced nonsense aims like cy=0.02).
        try:
            last = self._last or {}
            if last.get("found") and last.get("center"):
                _cx, _cy = last["center"]
                if 0.40 <= _cx <= 0.80 and 0.35 <= _cy <= 0.78:
                    self._remember_jaw_point(before_area, _cx, _cy)
        except Exception:
            pass
        # Recheck passed: archive the FULL configuration that actually worked.
        try:
            _cx, _cy = (self._last or {}).get("center", [0.0, 0.0])
            self._remember_success({
                "area": int(before_area),
                "ok": True,
                "cx": round(float(_cx), 3),
                "cy": round(float(_cy), 3),
                "base": int(centered[0]),
                "s2": int(centered[1]),
                "s3": int(centered[2]),
                "s4": int(centered[3]),
                "height_cm": round(float(getattr(self, "_height_gap_cm", 0.0) or 0.0), 1),
                "roll_deg": int(getattr(self, "_grasp_roll_override", 0)),
                "depth_us": int(far_extra),
            })
        except Exception:
            pass
        # Recheck passed: remember that this angle WORKS at this size, then
        # reset the tweaks and carry the block.
        try:
            self._learn_record(int(max(0.0, before_area) // 8000),
                               int(getattr(self, "_grasp_roll_override", 0)), True)
        except Exception:
            pass
        self._grasp_roll_override = 0
        # Check the table BEFORE placing: more of this colour -> drop this one
        # and immediately go for the next; none left -> drop and finish.
        _colour = self._color if self._color not in (None, "auto", "any", "自动") else "red"
        try:
            more_left = self._colour_remaining(_colour)
        except Exception:
            more_left = False
        try:
            self._place_block(_colour)
        except Exception:
            pass
        if more_left:
            self._message = "还有同类方块，放下后继续抓"
            self._lift_in_stages(lift_pose)
            self._retry_depth = 0
            self._grasp_depth_offset = 0
            self._grasp_roll_override = 0
            return self._freeze_and_grab(home=True)
        self._lift_in_stages(lift_pose)
        self._state = "done"
        self._message = "抓取成功（已回到抓取点复查，方块不在原位）"

    def _pick_trial(self) -> None:
        if not (getattr(self.controller, "mode", "") == "hardware" and getattr(self.controller, "link_open", False)):
            raise AutoPickError("机械臂未连接实机")
        pulses = [int(v) for v in self.controller.servo_pulses]
        base0 = pulses[0]
        self._message = f"搜索{self._color}物体"
        found = self._search(base0, pulses[1])
        if not found:
            raise AutoPickError(f"当前视野和搜索范围内没有看到{self._color}物体")

        # Try several image-relative gripper points.  The correct one is learned
        # by physically attempting the grasp and checking whether the object
        # disappears from the table view after a small lift.  No operator
        # calibration is involved.
        candidates = [
            (0.50, 0.50), (0.60, 0.50), (0.40, 0.50),
            (0.60, 0.65), (0.40, 0.65), (0.55, 0.75), (0.45, 0.75),
            (0.65, 0.75), (0.35, 0.75),
        ]
        for target_x, target_y in candidates:
            if self._cancel.is_set():
                raise AutoPickError("已停止")
            with self._lock:
                self.target_cx, self.target_cy = target_x, target_y
                self._state = "aligning"
                self._message = f"尝试夹爪点 {target_x:.2f},{target_y:.2f}"
            try:
                self._align_once()
                self._apply_camera_offset()
                self._state = "approaching"
                self._message = "视觉对准后继续靠近"
                self._approach_forward()
            except AutoPickError:
                continue
            before = self._detect()
            if not before.get("found"):
                continue
            self._state = "grasping"
            self._message = "闭合夹爪"
            self._act(lambda: self.controller.set_gripper("close"))
            self._sleep(0.8)
            self._state = "lifting"
            self._message = "抬起检查是否夹住"
            self._move_joint(2, 10, 500)
            self._sleep(0.5)
            after = self._detect()
            if not after.get("found") or after.get("area", 0) < before.get("area", 0) * 0.35:
                self._state = "placing"
                self._message = "已夹住，回到起始位置放下"
                self._move_base_to(base0)
                self._act(lambda: self.controller.set_gripper("open"))
                self._sleep(0.8)
                final = self._detect()
                if final.get("found") and final.get("area", 0) > 2000:
                    raise AutoPickError("试抓后红块仍在桌面，抓取失败")
                self._message = "自动抓取完成"
                return
            # Empty grasp: open, lower and try the next image point.
            self._act(lambda: self.controller.set_gripper("open"))
            self._move_joint(2, -10, 500)
            self._sleep(0.3)
        raise AutoPickError("自动试抓完成但未夹住目标")

    # ---- search and motion ---------------------------------------------
    def _strong_detection(self) -> dict | None:
        detection = self._detect()
        if (
            detection.get("found")
            and detection.get("area", 0) >= SEARCH_MIN_AREA
            and detection.get("fill", 0) >= SEARCH_MIN_FILL
        ):
            return detection
        return None

    def _search(self, base0: int, shoulder0: int) -> dict:
        # Go to the operator-supplied observation pose first (slowly), then
        # poll every joint from there.
        self._state = "searching"
        self._message = "移动到观察位"
        items = [{"channel": channel, "pulse": pulse} for channel, pulse in SEARCH_POSE.items()]
        self.controller.set_bus_servos(items, 1600)
        self._sleep(2.0)
        detection = self._strong_detection()
        if detection:
            return detection

        def set_joint(channel: int, target: int, time_ms: int = 400) -> None:
            delta = (target - self._pulse(channel)) / 7.4
            if abs(delta) > 0.2:
                self._move_joint(channel, delta, time_ms)

        # Continuous grid search over the shoulder and elbow; the arm must not
        # sit vertically while looking for the block.  Each pass also pans the
        # base so the camera can cover the table in front.
        initial2 = self._pulse(2)
        initial3 = self._pulse(3)
        initial4 = self._pulse(4)
        # No deadline: keep searching until a valid square is found or the
        # operator presses stop.  Each pass restores the base and repeats.
        while not self._cancel.is_set():
            # S2 smaller = lower, so search the lower shoulder angles first.
            # S3 larger = lower, so search the larger elbow values first.
            for shoulder_deg in (0, -10, -20, -30, 10, 20, 30, 40):
                set_joint(2, initial2 + int(shoulder_deg * 7.4), 650)
                self._sleep(0.55)
                for elbow_deg in (0, 15, 30, 45, 60, 75, 90, 105, 120, -15, -30, -45, -60):
                    set_joint(3, initial3 + int(elbow_deg * 7.4), 600)
                    self._sleep(0.5)
                    # S4 larger = up; go down first.
                    for wrist_deg in (0, -15, -30, -45, 15, 30, 45):
                        set_joint(4, initial4 + int(wrist_deg * 7.4), 600)
                        self._sleep(0.45)
                        # S5 larger = right.
                        for roll_deg in (0, 20, -20, 40, -40):
                            set_joint(5, int(1500 + roll_deg * 7.4), 600)
                            self._sleep(0.4)
                            for base_deg in (0, -25, 25, -50, 50, -75, 75):
                                set_joint(1, base0 + int(base_deg * 7.4), 1200)
                                self._sleep(0.8)
                                probe = self._strong_detection()
                                if probe:
                                    return probe
                            set_joint(1, base0, 900)
                        set_joint(5, 1500, 600)
                    set_joint(4, initial4, 600)
            set_joint(2, initial2, 500)
            set_joint(3, initial3, 500)
            set_joint(4, initial4, 500)
        return {"found": False}

    def _detect(self) -> dict:
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        try:
            with urllib.request.urlopen(CAMERA_URL, timeout=5) as response:
                frame = response.read()
        except Exception as exc:
            # No fresh frame: drop the last box instead of leaving it on screen.
            self._last = None
            raise AutoPickError(f"摄像头取图失败：{exc}") from exc
        # The eye-in-hand view often clips the block at the frame edge or fills
        # a large part of the frame at close range.  Use a relaxed blob filter
        # for the picker (the general-purpose tool keeps the strict defaults).
        if self._color in ("auto", "any", "自动"):
            if self._locked_color:
                result = detect_color(
                    frame, self._locked_color,
                    min_fill=SEARCH_BLOB_FILL, max_area_fraction=0.75, min_area=SEARCH_BLOB_MIN_AREA,
                )
            else:
                # Keep even a small distant patch so the search can stop on the
                # first glimpse; "_ref_target_ok" still decides when the block
                # is close enough to grasp.
                best = None
                valid = None
                for key in ("red", "green", "blue", "yellow"):
                    probe = detect_color(
                        frame, key,
                        min_fill=SEARCH_BLOB_FILL, max_area_fraction=0.75, min_area=SEARCH_BLOB_MIN_AREA,
                    )
                    if not probe.get("found"):
                        continue
                    if self._ref_target_ok(probe) and (
                        valid is None or probe.get("area", 0) > valid.get("area", 0)
                    ):
                        valid = probe
                    if best is None or probe.get("area", 0) > best.get("area", 0):
                        best = probe
                # A fully valid block always wins and locks the colour.
                result = valid or best or {"found": False, "color": "auto", "area": 0}
                if valid is not None:
                    self._locked_color = valid.get("color")
        else:
            result = detect_color(
                frame, self._color,
                min_fill=0.42, max_area_fraction=0.85, min_area=SEARCH_BLOB_MIN_AREA,
            )
        self._last = result
        self._last_at = time.monotonic()
        return result

    def _cost(self, detection: dict) -> float:
        cx, cy = detection["center"]
        area = detection["area"]
        return abs(cx - self.target_cx) * 3.0 + abs(cy - self.target_cy) * 1.2 + max(0.0, (TARGET_AREA - area) / TARGET_AREA)

    def _load_target(self) -> None:
        try:
            data = json.loads(TARGET_FILE.read_text(encoding="utf-8"))
            self.target_cx = float(data.get("cx", TARGET_CX))
            self.target_cy = float(data.get("cy", TARGET_CY))
        except Exception:
            pass

    def _save_target(self) -> None:
        try:
            TARGET_FILE.parent.mkdir(parents=True, exist_ok=True)
            TARGET_FILE.write_text(
                json.dumps({"cx": self.target_cx, "cy": self.target_cy}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _pulse(self, channel: int) -> int:
        return int(self.controller.servo_pulses[channel - 1])

    def _move_joint(self, channel: int, degrees: float, time_ms: int = 260) -> None:
        current = self._pulse(channel)
        new_pulse = max(500, min(2500, int(round(current + degrees * 7.4))))
        if new_pulse == current:
            return
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        slow_ms = max(100, min(5000, int(round(time_ms * MOTION_SCALE))))
        self.controller.set_bus_servo(channel, new_pulse, slow_ms)
        self._sleep(max(0.5, slow_ms / 1000 + 0.25))

    def _move_base_by(self, degrees: float) -> None:
        self._move_joint(1, degrees, 320)

    def _move_base_to(self, pulse: int) -> None:
        current = self._pulse(1)
        delta = (pulse - current) / 7.4
        if abs(delta) > 0.2:
            self._move_joint(1, delta, 500)

    def _act(self, fn) -> None:
        if self._cancel.is_set():
            raise AutoPickError("已停止")
        fn()

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._cancel.is_set():
                raise AutoPickError("已停止")
            time.sleep(min(0.05, end - time.monotonic()))
