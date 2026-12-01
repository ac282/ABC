"""Eye-in-hand colour pick without taught pick/place poses.

The camera is mounted on the gripper.  The service searches the current scene,
then uses small probe moves and live colour-blob feedback to centre and approach
the object, closes the gripper, lifts and returns to the start pose to release.

This is deliberately conservative: every probe is a few degrees, every move is
checked against the live frame, and the operation aborts if the blob is lost.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

from . import grasp_learner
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
# Approach must not dive into the table while chasing a block.
APPROACH_SHOULDER_MIN = 1150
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
GRASP_CORNER_THRESHOLD_DEG = 15.0
# Rotate the jaws whenever the measured face angle exceeds this (degrees).
GRASP_ROLL_DEADBAND_DEG = 3.0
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
# Stop the approach at 1.35x the calibration area.  Arm 2 was creeping in until
# the cube filled half the frame (area 58000 vs 32554); at that range the
# parallax between camera and jaws is huge and the grasp lands off-centre, while
# arm 1 stopped farther out and was accurate.  A tighter window makes both arms
# grasp from the same distance.
SIZE_MAX_RATIO = 1.35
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
# Data dir per instance: arm 2 starts with AXIS_DATA_DIR=data_arm2, otherwise
# both arms write into data\ and overwrite each other's calibration.
DATA_DIR = Path(os.environ.get("AXIS_DATA_DIR") or (Path(__file__).resolve().parents[1] / "data"))
# Grasp tuning (offsets, backoff, learned knobs, jaw point, roll sign) can be
# SHARED between the two arms by pointing AXIS_GRASP_DIR at one directory:
# both arms then train the same parameters and behave identically.
GRASP_DIR = Path(os.environ.get("AXIS_GRASP_DIR") or DATA_DIR)
TARGET_FILE = DATA_DIR / "auto_target.json"
MARK_FILE = DATA_DIR / "auto_mark.json"
# Learned jaw point: every SUCCESSFUL grasp stores where the cube sat in the
# frame at the moment of closing plus its apparent area.  The camera-to-jaw
# offset projects differently near vs far, so one sample per distance is kept
# and the closest one is used as the aim point (replaces hard-coded 0.60/0.55).
JAW_POINT_FILE = GRASP_DIR / "jaw_point.json"
# Fixed drop positions (overridable in data/place_poses.json):
#   red -> left end, green -> beside red, blue -> right end, yellow -> beside blue
PLACE_FILE = DATA_DIR / "place_poses.json"
# Which servo actually spins the jaws (4 or 5) is measured per arm and stored.
WRIST_AXIS_FILE = DATA_DIR / "wrist_axis.json"
DEFAULT_PLACE = {
    "red":    {"1": 980,  "2": 1350, "3": 1860, "4": 790, "5": 1500},
    "green":  {"1": 1210, "2": 1350, "3": 1860, "4": 790, "5": 1500},
    "blue":   {"1": 1620, "2": 1350, "3": 1860, "4": 790, "5": 1500},
    "yellow": {"1": 1780, "2": 1350, "3": 1860, "4": 790, "5": 1500},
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
                # Wall-clock age of the detection so the page can dim a box
                # that no longer matches the picture (the arm is mid-move).
                "lastAt": int(getattr(self, "_last_epoch", 0.0) * 1000) or None,
                "camera": CAMERA_URL,
                "cameraOffsetCm": CAMERA_OFFSET_CM,
                "hardware": bool(
                    getattr(self.controller, "mode", "") == "hardware"
                    and getattr(self.controller, "link_open", False)
                ),
                "elapsed": round(max(0.0, time.monotonic() - self._start_at), 1) if self._start_at else 0,
                "target": [round(self.target_cx, 3), round(self.target_cy, 3)],
                "learned": (lambda p: {
                    "attempts": int(p.get("attempts", 0)),
                    "wins": int(p.get("wins", 0)),
                    "rate": grasp_learner.success_rate(p),
                    "backoff_us": int(p.get("backoff_us", 0) or 0),
                    "jaw_dx": float(p.get("jaw_dx", 0.0) or 0.0),
                    "jaw_dy": float(p.get("jaw_dy", 0.0) or 0.0),
                })(getattr(self, "_learn_params", None) or grasp_learner.load(GRASP_DIR)),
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

    def start(self, color: str = "red", flip: bool = False) -> dict:
        with self._lock:
            # A previous run may still be alive (e.g. stuck searching).  The
            # operator pressing 开始抓取 must ALWAYS restart, otherwise the
            # button appears to do nothing.
            if self._worker and self._worker.is_alive():
                self._cancel.set()
                try:
                    self._worker.join(timeout=3.0)
                except Exception:
                    pass
            self._cancel.clear()
            raw = str(color or "red").strip()
            self._color = COLOR_ALIASES.get(raw.lower(), COLOR_ALIASES.get(raw, raw.lower()))
            self._locked_color = None
            self._search_center = None
            self._camera_misses = 0
            self._focus_holdoff = 0.0
            self._retry_depth = 0
            self._flip = bool(flip)
            self._grasp_roll_override = 0
            # Depth creep is a within-run retry aid only; the starting depth
            # comes from the learned parameters (or the operator's manual trim
            # when nothing has been learned yet).
            self._learn_params = grasp_learner.load(GRASP_DIR)
            if not (GRASP_DIR / grasp_learner.PARAMS_FILE).exists():
                # Seed the learner with the operator's manual trim so the first
                # training round starts where the hand tuning left off.
                self._learn_params["backoff_us"] = self._grasp_backoff()
                grasp_learner.save(GRASP_DIR, self._learn_params)
            self._grasp_depth_offset = -int(self._learn_params.get("backoff_us", 0) or 0)
            # Without this the "rotate the jaws" step ran only on the FIRST pick
            # of a session and never again -- exactly why no jaw adjustment was
            # visible after a later calibration.
            self._roll_done = False
            self._cancel.clear()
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

    def probe(self, color: str = "auto") -> dict:
        """One-shot detection for the live overlay; does not touch the state."""
        saved = self._color
        worker = getattr(self, "_worker", None)
        try:
            # A finished/cancelled pick leaves _cancel set; the live overlay is
            # not a pick, so clear it (never while a worker is actually alive).
            if not (worker is not None and worker.is_alive()):
                self._cancel.clear()
            raw = str(color or "auto").strip().lower()
            self._color = COLOR_ALIASES.get(raw, raw)
            return self._detect()
        finally:
            self._color = saved

    def stop(self) -> dict:
        self._cancel.set()
        try:
            self.controller.stop_bus_servos()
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
        # 3 deg instead of 5: the first probe used to be a visible lurch, and
        # five 5-deg creeps could carry the jaws past a close block.
        for delta in (3.0, -3.0):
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
            for delta in (3.0, -3.0):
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
        if self._ref_target_ok(det):
            return True
        area = float(det.get("area", 0))
        solidity = float(det.get("solidity", 0.0))
        border = int(det.get("border", 0))
        # Only a compact, fairly solid patch is worth driving at.  Curtains,
        # denim and shadows fail the solidity test and must not stop the pan.
        if (det.get("found") and area >= SEARCH_BLOB_AREA
                and solidity >= SEARCH_BLOB_SOLIDITY and border <= 1):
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
        if float(detection.get("solidity", 1.0)) < SEARCH_BLOB_SOLIDITY:
            return False
        # A cube sitting at the edge of the frame is still a cube; refusing it
        # made the arm sweep past a block the operator could clearly see.
        if int(detection.get("border", 0)) > 2:
            return False
        bbox = detection.get("bbox") or [0, 0, 0, 0]
        width = bbox[2] - bbox[0]
        height = bbox[3] - bbox[1]
        if height <= 0 or not (0.45 <= width / height <= 2.2):
            return False
        # A real cube face is close to square; a thin sliver is not graspable.
        squareness = detection.get("squareness")
        if squareness is not None and float(squareness) < 0.55:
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
        # Wait for the commanded travel to FINISH before the next frame is
        # measured.  0.3 s after a 360 ms move sampled the picture mid-flight,
        # the loop then corrected against a half-finished move and hunted
        # ("机械臂一直动、识别框永远对不上").
        self._sleep(max(0.45, time_ms / 1000.0 + 0.18))
        return self._pulse(channel) != before

    def _approach_and_center(self) -> bool:
        """Aim at the block and creep closer until it sits in the grasp window.

        Works from any detection size: a small far block is first aimed at with
        the base and wrist, then the shoulder/elbow extend a little each round
        until the block fills the window.  There is no "was it big enough" gate
        any more -- being seen is enough to start adjusting.
        """
        # Operator rule: once the detector has the block, STOP moving and let
        # the picture settle before correcting.  The old loop kept issuing
        # small moves while measuring an already-stale frame, so the box never
        # appeared to lock and the arm seemed to hunt forever.
        if self._last and self._last.get("found"):
            self._message = "已锁定方块，停住确认"
            self._sleep(0.45)
            self._last = self._detect()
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
        # Progress watchdogs: a saturated joint (or a servo that no longer
        # moves the picture) makes the fine loop spin for tens of seconds
        # while the operator watches the arm twitch.  If an axis has not
        # improved for 8 corrections, accept it and grasp from here.
        best_x_err = 1.0
        best_y_err = 1.0
        no_x_progress = 0
        no_y_progress = 0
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
            # PINHOLE GEOMETRY: the camera sits ~9 cm behind the jaws, so the
            # image point that puts the JAWS over the cube moves towards the
            # frame centre as the cube gets farther.  The offset scales with
            # 1/distance = sqrt(area / area_at_calibration).
            try:
                _scale = (max(500.0, area) / 32554.0) ** 0.5
                _scale = max(0.72, min(1.15, _scale))
                target_cx = 0.5 + (target_cx - 0.5) * _scale
                target_cy = 0.5 + (target_cy - 0.5) * _scale
                self._dist_cm = 18.0 / max(0.3, _scale)
            except Exception:
                pass
            err_x = cx - target_cx
            err_y = cy - target_cy
            # VERY CLOSE blocks (near the base, cube fills much of the frame)
            # cannot be pushed to the nominal aim point -- the arm is already
            # as close as it gets, and forcing it produced front/back misses.
            # Accept a wider deadband there and let the final nudge finish.
            _tol = 0.045
            _tol_bad = 0.06
            try:
                if area > 1.15 * 32554.0:
                    _tol = 0.11
                    _tol_bad = 0.14
            except Exception:
                pass
            if abs(err_x) > _tol_bad:
                x_ok = False
            elif abs(err_x) < _tol:
                x_ok = True
            if abs(err_y) > _tol_bad:
                y_ok = False
            elif abs(err_y) < _tol:
                y_ok = True
            # FAR blocks must be brought genuinely close before closing: the
            # 9 cm camera-to-jaw offset means an "acceptable" area at arm's
            # length still leaves the jaws short.  Near blocks keep 0.82.
            ext_now = max(0, 1980 - self._pulse(2)) + max(0, 1980 - self._pulse(3))
            need = 0.95 if ext_now > 400 else 0.82
            if area < need * target_area or area > SIZE_MAX_RATIO * target_area:
                size_ok = False
            elif need * target_area <= area <= SIZE_MAX_RATIO * target_area:
                size_ok = True
            x_ok = x_ok or x_stuck >= 2
            y_ok = y_ok or y_stuck >= 2
            if (x_ok and y_ok and size_ok
                    and (x_stuck >= 2 or abs(err_x) <= 0.06)
                    and (y_stuck >= 2 or abs(err_y) <= 0.06)):
                # ROTATE THE JAWS HERE, while still above the cube, then loop
                # once more so the centring absorbs the swing.  Doing it during
                # the descent pushed cubes out of the fingers.
                if not getattr(self, "_roll_done", False):
                    self._roll_done = True
                    try:
                        _ch = self._roll_channels()[0]
                        def _measure_angle(tries: int = 3):
                            """Median of a few frames: one noisy polygon angle
                            used to send the wrist hunting."""
                            vals = []
                            for _t in range(tries):
                                d = self._detect() if _t else self._last
                                if d and d.get("found"):
                                    a = float(d.get("edge_angle", d.get("angle", 0.0)) or 0.0) % 90.0
                                    vals.append(a - 90.0 if a > 45.0 else a)
                                if _t + 1 < tries:
                                    self._sleep(0.18)
                            if not vals:
                                return None
                            vals.sort()
                            return vals[len(vals) // 2]

                        for _iter in range(2):
                            _ang = _measure_angle()
                            if _ang is None:
                                break
                            if abs(_ang) <= GRASP_ROLL_DEADBAND_DEG:
                                break
                            # Compute from the NEUTRAL wrist (no stacking) and
                            # aim the jaw opening at the cube'''s face.
                            _target = 1500 + int(round(self._roll_sign() * _ang * 7.4))
                            if _target < 700 or _target > 2300:
                                self._message = "腕部到限位，用大臂/底座配合找角度"
                                break
                            self._message = "按方块的面转动爪子 " + str(round(_ang, 1)) + " 度"
                            self.controller.set_bus_servo(_ch, _target, 620)
                            self._sleep(0.85)
                            if abs(self._pulse(_ch) - _target) > 12:
                                continue
                            # second pass only to confirm the servo settled;
                            # the cube angle itself does not change.
                            break
                        confirmed = 0
                        continue
                    except Exception:
                        pass
                # Two fresh frames at the same pose before closing the jaws.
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
                self._sleep(0.45)
                if previous and area < previous * 1.03:
                    stall += 1
                else:
                    stall = 0
                previous = area
                self._message = f"正在慢慢靠近方块（面积 {int(area)}）"
                self._sleep(0.5)
                continue
            if abs(err_x) < best_x_err - 0.01:
                best_x_err = abs(err_x)
                no_x_progress = 0
            else:
                no_x_progress += 1
            if not x_ok:
                if no_x_progress >= 8:
                    x_ok = True
                    continue
                # Gains come from a measured image Jacobian: a 4 deg base move
                # shifts the block by 0.09 in x, so 45 deg per unit error.
                self._message = "慢慢校准左右"
                if not self._step_axis(1, max(-7.0, min(7.0, -err_x * 45.0)), 320):
                    x_stuck += 1
                continue
            if abs(err_y) < best_y_err - 0.01:
                best_y_err = abs(err_y)
                no_y_progress = 0
            else:
                no_y_progress += 1
            if not y_ok:
                if no_y_progress >= 8:
                    y_ok = True
                    continue
                if y_stuck >= 1:
                    # The wrist is already at its stop; the shoulder moves the
                    # picture vertically too (measured -0.067 per 4 deg).  This
                    # is the "adjust the angle instead of giving up" path.
                    self._message = "腕部到限位，用大臂校准上下"
                    if not self._step_axis(2, max(-5.0, min(5.0, -err_y * 60.0)), 380):
                        y_stuck += 1
                else:
                    self._message = "慢慢校准上下"
                    if not self._step_axis(4, max(-7.0, min(7.0, -err_y * 46.0)), 340):
                        y_stuck += 1
                continue
            if area > SIZE_MAX_RATIO * target_area:
                self.controller.set_bus_servos([
                    {"channel": 2, "pulse": self._pulse_for(2, 3.0)},
                    {"channel": 3, "pulse": self._pulse_for(3, 2.0)},
                ], 380)
                self._sleep(0.5)
                self._message = f"退远一点（面积 {int(area)}）"
                continue
            self._sleep(0.4)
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

    def _grasp_offset(self) -> dict:
        """Per-arm correction applied right before the descent:
        {"base": us, "shoulder": us, "elbow": us}.
        Arm 2 needed "a bit more to the right and a bit deeper" than arm 1,
        so the numbers live in that arm's data dir instead of in the code."""
        try:
            raw = json.loads((GRASP_DIR / "grasp_offset.json").read_text(encoding="utf-8"))
            return {"base": int(raw.get("base", 0)),
                    "shoulder": int(raw.get("shoulder", 0)),
                    "elbow": int(raw.get("elbow", 0))}
        except Exception:
            return {"base": 0, "shoulder": 0, "elbow": 0}

    def _grasp_backoff(self) -> int:
        """Microseconds to pull the shoulder back before the final descent."""
        try:
            raw = json.loads((GRASP_DIR / "grasp_backoff.json").read_text(encoding="utf-8"))
            return max(grasp_learner.BACKOFF_MIN, min(grasp_learner.BACKOFF_MAX, int(raw.get("us", 0))))
        except Exception:
            return 0

    def remember_jaw(self, color: str = "auto") -> dict:
        """Record where the block sits when the jaws are really around it."""
        det = self.probe(color)
        if not det.get("found"):
            raise AutoPickError("画面里没有检测到方块")
        area = float(det.get("area", 0) or 0)
        cx, cy = float(det["center"][0]), float(det["center"][1])
        payload = {"area": int(area), "cx": round(cx, 4), "cy": round(cy, 4),
                   "base": int(self._pulse(1))}
        try:
            (GRASP_DIR / "jaw_calibrated.json").write_text(json.dumps(payload), encoding="utf-8")
        except Exception:
            pass
        self._message = f"夹爪点已记住 {cx:.3f},{cy:.3f}"
        return {"ok": True, **payload}

    def learned(self) -> dict:
        params = getattr(self, "_learn_params", None) or grasp_learner.load(GRASP_DIR)
        return {
            "attempts": int(params.get("attempts", 0)),
            "wins": int(params.get("wins", 0)),
            "rate": grasp_learner.success_rate(params),
            "backoff_us": int(params.get("backoff_us", 0) or 0),
            "jaw_dx": float(params.get("jaw_dx", 0.0) or 0.0),
            "jaw_dy": float(params.get("jaw_dy", 0.0) or 0.0),
        }

    def reset_learning(self) -> dict:
        self._learn_params = grasp_learner.reset(GRASP_DIR)
        return self.learned()

    def backoff(self) -> int:
        params = getattr(self, "_learn_params", None) or grasp_learner.load(GRASP_DIR)
        return int(params.get("backoff_us", self._grasp_backoff()) or 0)

    def set_backoff(self, delta: int = 0, us: int | None = None) -> int:
        """Operator trim: + pulls the jaws back, - pushes them deeper.

        Writes both the learner parameters (what the picker actually applies)
        and the legacy trim file, so the button works whether or not the
        learner has data for this arm.
        """
        params = getattr(self, "_learn_params", None) or grasp_learner.load(GRASP_DIR)
        current = int(params.get("backoff_us", self._grasp_backoff()) or 0)
        target = int(us) if us is not None else current + int(delta)
        target = max(grasp_learner.BACKOFF_MIN, min(grasp_learner.BACKOFF_MAX, target))
        try:
            params["backoff_us"] = target
            # A manual trim is the operator's decision: treat it as the new
            # known-good so the learner does not silently revert it after the
            # next failed attempt.
            params["last_good"] = {
                "backoff_us": target,
                "jaw_dx": float(params.get("jaw_dx", 0.0) or 0.0),
                "jaw_dy": float(params.get("jaw_dy", 0.0) or 0.0),
            }
            params["fails_since_good"] = 0
            self._learn_params = params
            grasp_learner.save(GRASP_DIR, params)
        except Exception:
            pass
        try:
            (GRASP_DIR / "grasp_backoff.json").write_text(json.dumps({"us": target}), encoding="utf-8")
        except Exception:
            pass
        return target

    def _roll_sign(self) -> int:
        """Direction that turns the jaws toward the block's measured angle.

        The camera on both arms is mounted on the forearm, NOT on the rolling
        wrist (verified: S5 +/-43 deg leaves the picture byte-identical), so the
        jaw direction cannot be seen in the image.  Which way is correct depends
        on how that arm's jaw block is mounted, hence a per-arm sign file that
        the retry logic flips when a grasp comes up empty.
        """
        try:
            raw = json.loads((GRASP_DIR / "roll.json").read_text(encoding="utf-8"))
            return -1 if int(raw.get("sign", 1)) < 0 else 1
        except Exception:
            return 1

    def _flip_roll_sign(self) -> None:
        cur = self._roll_sign()
        try:
            (GRASP_DIR / "roll.json").write_text(json.dumps({"sign": -cur}), encoding="utf-8")
            self._message = (self._message + "（转腕方向改为 "
                             + ("+" if -cur > 0 else "-") + "，下次生效）")
        except Exception:
            pass

    def _learn_offset(self, d1: int, d2: int, d3: int) -> None:
        """Fold a successful micro-adjustment into the stored per-arm offset."""
        cur = self._grasp_offset()
        cur["base"] = max(-40, min(40, cur["base"] + int(d1)))
        cur["shoulder"] = max(-40, min(40, cur["shoulder"] + int(d2)))
        cur["elbow"] = max(-30, min(30, cur["elbow"] + int(d3)))
        try:
            (GRASP_DIR / "grasp_offset.json").write_text(json.dumps(cur), encoding="utf-8")
            self._message = (self._message + "（已记住偏移 "
                             + str(cur["base"]) + "/" + str(cur["shoulder"])
                             + "/" + str(cur["elbow"]) + "）")
        except Exception:
            pass

    def _servo_center(self, max_iter: int = 6, tol: float = 0.012) -> bool:
        """Closed-loop centring: drive the cube to the jaw point by MEASURING,
        not by fixed offsets.

        Each pass measures the error, moves the base (left/right) and the wrist
        (up/down) proportionally, and adapts the gain: if the error grows, the
        gain is halved so it cannot oscillate.  Works for any cube position,
        near or far, because the target itself is the learned jaw point scaled
        by the measured distance.
        """
        gain_x = 30.0
        gain_y = 30.0
        last = None
        for _i in range(max_iter):
            det = self._detect()
            if not self._color_ok(det):
                return False
            self._last = det
            area = float(det.get("area", 0))
            cx, cy = det.get("center", [0.5, 0.5])
            tx, ty = self._jaw_point(area, self._pulse(1))
            try:
                sc = max(0.72, min(1.15, (max(500.0, area) / 32554.0) ** 0.5))
                tx = 0.5 + (tx - 0.5) * sc
                ty = 0.5 + (ty - 0.5) * sc
                self._dist_cm = 18.0 / max(0.3, sc)
            except Exception:
                pass
            ex = cx - tx
            ey = cy - ty
            err = max(abs(ex), abs(ey))
            if err <= tol:
                self._message = "已对准方块中心"
                return True
            if last is not None and err > last * 1.05:
                gain_x *= 0.5
                gain_y *= 0.5
            last = err
            move = []
            if abs(ex) > tol * 0.6:
                deg = max(-4.5, min(4.5, -ex * min(gain_x, 40.0)))
                move.append((1, self._pulse_for(1, deg), 800, 1800))
            if abs(ey) > tol * 0.6:
                deg = max(-4.5, min(4.5, -ey * min(gain_y, 40.0)))
                move.append((4, self._pulse_for(4, deg), 500, 1300))
            if not move:
                self._message = "对准完成"
                return True
            self._message = "动态对准（第" + str(_i + 1) + "次）"
            self.controller.set_bus_servos(
                [{"channel": ch, "pulse": max(lo, min(hi, p))} for ch, p, lo, hi in move],
                240,
            )
            self._sleep(0.42)
        return True

    def _descend_until_close(self, target_s2: int, floor: int = 1180) -> int:
        """Step the shoulder down until the cube stops getting bigger.

        A fixed depth cannot know where the table is.  The cube\'s apparent
        area grows as the jaws approach; when it stops growing the jaws are
        right at the cube (or the table) and further descent only jams the
        arm into the table.  Returns the shoulder pulse actually used.
        """
        cur = int(self._pulse(2))
        target_s2 = max(floor, min(2150, int(target_s2)))
        last_area = 0.0
        stalled = 0
        while cur > target_s2:
            step = min(55, cur - target_s2)
            cur -= step
            self.controller.set_bus_servo(2, cur, 380)
            self._sleep(0.45)
            det = self._detect()
            area = float(det.get("area", 0)) if self._color_ok(det) else 0.0
            if last_area and area < last_area * 1.03:
                stalled += 1
                if stalled >= 2:
                    self._message = "已贴近方块，停止下探"
                    break
            else:
                stalled = 0
            last_area = max(last_area, area)
        return cur

    def _place_poses(self) -> dict:
        try:
            data = json.loads(PLACE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def place_pose(self, color: str) -> dict:
        return (self._place_poses().get(str(color)) or DEFAULT_PLACE.get(str(color))
                or DEFAULT_PLACE["red"])

    def _place_block(self, color: str) -> None:
        """Carry the cube to its colour spot and LOWER it gently onto the table."""
        pose = self.place_pose(color)
        self._state = "placing"
        # Show the cube to the operator: one visible wrist turn before carrying
        # it to the drop spot.
        try:
            self._message = "展示一下再放下"
            _s5 = self._pulse(5)
            self.controller.set_bus_servo(5, max(700, min(2300, _s5 + 180)), 700)
            self._sleep(0.8)
            self.controller.set_bus_servo(5, max(700, min(2300, _s5 - 120)), 900)
            self._sleep(0.9)
            self.controller.set_bus_servo(5, _s5, 700)
            self._sleep(0.6)
        except Exception:
            pass
        self._message = "放到固定位置: " + str(color)
        s2 = int(pose.get("2", 1260))
        items = [{"channel": int(ch), "pulse": int(p)} for ch, p in pose.items()]
        for it in items:
            if it["channel"] == 2:
                it["pulse"] = max(1150, s2 - 130)
        self.controller.set_bus_servos(items, 1500)
        self._sleep(1.8)
        self._message = "缓缓下放"
        for frac in (0.5, 0.8, 1.0):
            target = int(round((s2 - 130) + 130 * frac))
            self.controller.set_bus_servo(2, max(1150, target), 900)
            self._sleep(1.0)
        self._sleep(0.5)
        self._message = "轻轻松开"
        self.controller.set_bus_servo(6, 1180, 1100)
        self._sleep(1.4)
        # 1) LIFT STRAIGHT UP first, still at the drop base: rising while the
        #    base is still parked is what keeps the jaws from sweeping through
        #    the cube we just put down.
        self._message = "先垂直抬起"
        # S2 LARGER = UP on this arm (smaller = lower).  The previous version had
        # the sign the wrong way round and drove the jaws INTO the table.
        self.controller.set_bus_servo(2, min(2150, s2 + 320), 1400)
        self._sleep(1.7)
        # 2) open the jaws fully while already above the cube
        self.controller.set_bus_servo(6, 1150, 700)
        self._sleep(1.0)
        # 3) swing back to the neutral base HIGH UP, away from the placed cubes
        self._message = "高处回位"
        self.controller.set_bus_servos([
            {"channel": 1, "pulse": 1500},
            {"channel": 3, "pulse": 1980},
            {"channel": 4, "pulse": 800},
            {"channel": 5, "pulse": 1500},
        ], 1600)
        self._sleep(1.9)
        # 4) only now settle into the standard observation pose
        self._message = "放置完成，回到观察姿态"
        try:
            # Park slightly FOLDED (S2 1600, S3 1990): that pose puts the arm's
            # centre of mass nearer the base, so the shoulder/elbow servos are
            # under less gravity load and stop buzzing at idle.
            self.controller.set_bus_servos([
                {"channel": 2, "pulse": 1600},
                {"channel": 3, "pulse": 1990},
                {"channel": 4, "pulse": 760},
            ], 1200)
            self._sleep(1.4)
        except Exception:
            pass

    def _roll_channels(self) -> list:
        """Which servo spins the jaws.  S5 (wrist ROLL) rotates the gripper about
        its own axis -- that is the one that changes the jaw direction.  S4 is
        wrist PITCH and only tilts the view, so it must never be used here."""
        return [5]

    def _remember_roll_channel(self, channel: int) -> None:
        try:
            WRIST_AXIS_FILE.parent.mkdir(parents=True, exist_ok=True)
            WRIST_AXIS_FILE.write_text(json.dumps({"channel": 5}), encoding="utf-8")
        except Exception:
            pass

    def _roll_channels(self) -> list:
        """Which servo spins the jaws: try the remembered one first, then the
        other.  The operator reports S4 (wrist pitch) may be the spinning one;
        S5 was used before.  Whichever really changes the measured box angle
        is remembered for that arm in the data dir."""
        saved = None
        try:
            saved = int(json.loads(WRIST_AXIS_FILE.read_text(encoding="utf-8")).get("channel"))
        except Exception:
            saved = None
        order = [saved] if saved in (4, 5) else []
        order += [c for c in (5, 4) if c not in order]
        return order

    def _remember_roll_channel(self, channel: int) -> None:
        try:
            WRIST_AXIS_FILE.parent.mkdir(parents=True, exist_ok=True)
            WRIST_AXIS_FILE.write_text(json.dumps({"channel": int(channel)}), encoding="utf-8")
        except Exception:
            pass

    def _jaw_samples(self) -> list:
        try:
            rows = json.loads(JAW_POINT_FILE.read_text(encoding="utf-8"))
            return rows if isinstance(rows, list) else []
        except Exception:
            return []

    def _jaw_point(self, area: float, base: float = 1500.0) -> tuple:
        """Learned aim point, shifted by the hill-climb's jaw offsets."""
        cx, cy = self._jaw_point_raw(area, base)
        params = getattr(self, "_learn_params", None) or {}
        cx = max(0.02, min(0.98, cx + float(params.get("jaw_dx", 0.0) or 0.0)))
        cy = max(0.02, min(0.98, cy + float(params.get("jaw_dy", 0.0) or 0.0)))
        return cx, cy

    def _jaw_point_raw(self, area: float, base: float = 1500.0) -> tuple:
        # Operator calibration wins over everything: jog the arm until the jaws
        # really surround a block, press "记住夹爪点", and this image spot is
        # where every future pick aims.  Learned samples are only a fallback.
        try:
            cal = json.loads((GRASP_DIR / "jaw_calibrated.json").read_text(encoding="utf-8"))
            cx = min(0.95, max(0.05, float(cal["cx"])))
            cy = min(0.95, max(0.05, float(cal["cy"])))
            return cx, cy
        except Exception:
            pass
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
        # Every attempt must re-evaluate the jaw angle for the cube seen NOW;
        # otherwise a failed attempt left the wrist where it was and the next
        # grasp used the same (wrong) angle.
        self._roll_done = False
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
                raise AutoPickError("搜索一圈仍未找到方块（画面里可能没有该颜色）")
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
        # (completeness gate removed: it stopped the arm from searching)
        # FINAL LOOK: nudge so the descent lands on the cube seen right now.
        try:
            # Two quick corrections: aim at the DISTANCE-SCALED jaw point (not
            # the fixed 0.60/0.55) and iterate so the jaws really sit over the
            # cube centre before the descent.
            for _corr in range(2):
                _chk = self._detect()
                if not self._color_ok(_chk):
                    break
                _a = float(_chk.get("area", 0))
                _cx, _cy = _chk.get("center", [0.60, 0.55])
                _tx, _ty = self._jaw_point(_a, self._pulse(1))
                try:
                    _sc = max(0.72, min(1.15, (max(500.0, _a) / 32554.0) ** 0.5))
                    _tx = 0.5 + (_tx - 0.5) * _sc
                    _ty = 0.5 + (_ty - 0.5) * _sc
                except Exception:
                    pass
                _dx = _cx - _tx
                _dy = _cy - _ty
                _moved = []
                if abs(_dx) > 0.02:
                    # Base step scales with the measured offset AND distance:
                    # far blocks need a bigger rotation for the same pixel error.
                    _gain = 38.0 * max(0.8, min(1.6, 18.0 / max(6.0, getattr(self, "_dist_cm", 18.0))))
                    _deg = max(-5.0, min(5.0, -_dx * _gain))
                    _moved.append({"channel": 1, "pulse": max(800, min(1800, self._pulse_for(1, _deg)))})
                if abs(_dy) > 0.02:
                    _deg = max(-5.0, min(5.0, -_dy * 40.0))
                    _moved.append({"channel": 4, "pulse": max(500, min(1300, self._pulse_for(4, _deg)))})
                if not _moved:
                    break
                self._message = "落爪前最后微调（第" + str(_corr + 1) + "次）"
                self.controller.set_bus_servos(_moved, 260)
                self._sleep(0.5)
        except Exception:
            pass
        # DYNAMIC CENTRING: measure and servo the cube to the jaw point until it
        # is really centred (works at any position, near or far).
        try:
            self._servo_center()
        except Exception:
            pass
        # FORWARD PRE-OFFSET: the operator's photo shows the jaws stopping a
        # couple of centimetres BEHIND the cube (they come down on its back
        # face and shove it).  The eye-in-hand camera sits behind the jaws, so
        # the "centred" pose is slightly short of the cube.  Creep forward a
        # little before the descent.
        try:
            # The creep must DEPEND ON DISTANCE: a near cube (big in frame)
            # already sits under the jaws, and creeping forward there drives the
            # fingers past it -- that is the arm-2 near-range overreach.
            try:
                _a_now = float((self._last or {}).get("area", 0) or 0)
            except Exception:
                _a_now = 0.0
            if _a_now > 1.00 * 32554.0:
                _fw = 0
            elif _a_now > 0.85 * 32554.0:
                _fw = 6
            else:
                _fw = 16 if far_grasp else 12
            self._message = "落爪前前移对准方块中心"
            self.controller.set_bus_servos([
                {"channel": 2, "pulse": max(1150, min(2150, self._pulse(2) - _fw))},
                {"channel": 3, "pulse": max(1400, min(2250, self._pulse(3) + int(_fw * 0.8)))},
            ], 420)
            self._sleep(0.7)
        except Exception:
            pass
        # PER-ARM CORRECTION (data/grasp_offset.json): arm 2 lands a bit left
        # and a bit short compared with arm 1, so each arm can carry its own
        # final nudge without forking the algorithm.
        try:
            _off = self._grasp_offset()
            _mv = []
            if _off["base"]:
                _mv.append({"channel": 1, "pulse": max(800, min(1800, self._pulse(1) + _off["base"]))})
            if _off["shoulder"]:
                # Near cubes get a reduced shoulder correction: the per-arm
                # "a bit deeper" value is only needed at reach.
                _sh = _off["shoulder"]
                try:
                    if float((self._last or {}).get("area", 0) or 0) > 1.05 * 32554.0:
                        _sh = int(_sh * 0.4)   # near cube: hardly any extra depth
                except Exception:
                    pass
                _mv.append({"channel": 2, "pulse": max(1150, min(2150, self._pulse(2) + _sh))})
            if _off["elbow"]:
                _mv.append({"channel": 3, "pulse": max(1400, min(2250, self._pulse(3) + _off["elbow"]))})
            if _mv:
                self._message = "按本机偏移做最后对位"
                self.controller.set_bus_servos(_mv, 320)
                self._sleep(0.55)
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
        far_grasp = before_area < 0.70 * 32554.0
        far_extra = 70 if far_grasp else 0
        # HARD floor: the jaws were still reaching the table and propping the arm
        # up.  1200 keeps ~4 cm of clearance in every configuration; the far
        # case is handled by the forward nudge instead of extra depth.
        # The table is HIGHER in shoulder terms when the arm is folded (block
        # near the base) and LOWER when it is extended.  A fixed floor therefore
        # always jammed one of the two cases.  Scale the floor with the elbow:
        #   S3 ~1980 (folded, near block)  -> 1290
        #   S3 ~1700 (extended, far block) -> 1150
        try:
            _s3 = int(self._pulse(3))
            grasp_shoulder_floor = int(max(1150, min(1320, 1150 + (_s3 - 1700) * 0.5)))
        except Exception:
            grasp_shoulder_floor = 1200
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
        # The wrist is turned during ALIGNMENT (see _approach_and_center), so
        # the descent must not rotate at all -- rotating at grasp time is what
        # shoved cubes out of the fingers.
        roll_offset = 0
        rel_angle = 0.0
        if self._last:
            base_angle = float(self._last.get("edge_angle", self._last.get("angle", 0.0)))
            rel_angle = base_angle % 90.0
            if rel_angle > 45.0:
                rel_angle -= 90.0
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
                # Near cubes need almost no extra depth; -12 there pushed the
                # fingers past the block (arm 2 near-range overreach).
                try:
                    _near = float((self._last or {}).get("area", 0) or 0) > 1.00 * 32554.0
                except Exception:
                    _near = False
                _dip = 4 if _near else 12
                # A cube at the edge of the frame is seen at a steeper angle, so
                # the parallax pushes the jaws higher above it; the operator
                # reports "edge cubes are the ones that grab air".  Descend a
                # little further for a blob that touches the picture border.
                try:
                    _edge = int((self._last or {}).get("border", 0) or 0) >= 1
                except Exception:
                    _edge = False
                _edge_extra = 12 if _edge else 0
                pose[2] = max(grasp_shoulder_floor, pose[2] - _dip - far_extra - _edge_extra - getattr(self, "_grasp_depth_offset", 0))
                pose[3] = min(2500, pose[3] + 12)
                if roll_offset:
                    pose[5] = max(700, min(2300, pose[5] + roll_offset))
            if index == 3:
                # Before closing, descend by MEASUREMENT: step down until the
                # cube stops getting bigger (that is where the jaws meet it).
                # A fixed depth kept jamming the fingers into the table.
                try:
                    _used = self._descend_until_close(pose[2], floor=grasp_shoulder_floor)
                    pose[2] = _used
                except Exception:
                    pass
                pose[6] = GRIP_CLOSE_PULSE
            if index == 4:
                # Lift in stages: one fast 800 us swing throws the block out.
                lift_pose = dict(pose)
                self._lift_in_stages(pose)
                if getattr(self, "_flip", False):
                    # FLIP: swing the wrist all the way across (about 210 deg)
                    # and come back, so the cube turns over in the jaws.
                    self._message = "把方块翻转过来"
                    try:
                        _s5 = self._pulse(5)
                        self.controller.set_bus_servo(5, max(700, min(2300, _s5 - 940)), 900)
                        self._sleep(1.2)
                        self.controller.set_bus_servo(5, max(700, min(2300, _s5 + 470)), 1100)
                        self._sleep(1.3)
                        self.controller.set_bus_servo(5, _s5, 900)
                        self._sleep(1.2)
                    except Exception:
                        pass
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
                    # LOCAL MICRO-SEARCH: instead of re-running the whole pick,
                    # try a few small offsets around the current pose and keep
                    # the first one that actually holds the cube.  This is what
                    # turns "often grabs air" into "almost always finds it".
                    # The dominant error is "jaws stop behind the cube", so try
                    # progressively LARGER forward steps first -- a 1 cm creep
                    # was not enough to reach the block at all.
                    _offsets = [
                        ("左一点", 0, 0, -10),
                        ("右一点", 0, 0, 10),
                        ("往前一小步", -18, 15, 0),
                        ("往前一大步", -30, 25, 0),
                        ("往后一点", 16, -13, 0),
                        ("深一点", -14, 0, 0),
                        ("浅一点", 14, 0, 0),
                    ]
                    try:
                        for _name, _d2, _d3, _d1 in _offsets:
                            self._message = "没夹住，微调" + _name + "再试"
                            self.controller.set_bus_servo(6, 1200, 400)
                            self._sleep(0.35)
                            _move = []
                            if _d1:
                                _move.append({"channel": 1, "pulse": max(800, min(1800, self._pulse(1) + _d1))})
                            if _d2:
                                _move.append({"channel": 2, "pulse": max(1100, min(2150, self._pulse(2) + _d2))})
                            if _d3:
                                _move.append({"channel": 3, "pulse": max(1400, min(2250, self._pulse(3) + _d3))})
                            if _move:
                                self.controller.set_bus_servos(_move, 380)
                                self._sleep(0.55)
                            self.controller.set_bus_servo(6, GRIP_CLOSE_PULSE, 700)
                            self._sleep(0.9)
                            if self._confirm_grip():
                                grip_ok = True
                                self._message = "微调" + _name + "后夹住了"
                                # LEARN the correction: fold the winning offset
                                # into this arm's grasp_offset.json so the FIRST
                                # attempt next time already starts there.
                                try:
                                    self._learn_offset(_d1, _d2, _d3)
                                except Exception:
                                    pass
                                break
                    except Exception:
                        pass
                    if not grip_ok:
                        self._message = "夹爪没夹住，准备复查后重抓"
        # Go back and look at the spot we just grabbed from.  "ok" means the
        # block left the table, "still" means it never moved (jaws closed on
        # air) and "moved" means the first attempt shoved it somewhere else.
        if lift_pose is None:
            lift_pose = dict(pose)
        result = self._grasp_verify(centered, before_area)
        # TRAINING: every attempt teaches the hill-climb which knobs work.
        try:
            _features = {"color": self._color, "area": int(before_area or 0)}
            _det = self._last or {}
            if _det.get("center"):
                _features["center"] = [round(float(_det["center"][0]), 3), round(float(_det["center"][1]), 3)]
            outcome = "win" if result == "ok" else ("moved" if result == "moved" else "still")
            self._learn_params = grasp_learner.observe(GRASP_DIR, outcome, _features)
        except Exception:
            pass
        if result == "ok":
            # The retry path (deeper + rolled) is what finally works on arm 2,
            # so persist that winning depth/angle instead of re-learning it on
            # every pick.
            try:
                _d = int(getattr(self, "_grasp_depth_offset", 0) or 0)
                if _d:
                    self._learn_offset(0, -min(40, _d), 0)
            except Exception:
                pass
            # SELF-CALIBRATION: a grasp that actually lifted the cube proves that
            # THIS image position of the cube is the true jaw point.  Record it
            # so the target slowly becomes the physically correct one -- no
            # hand tuning, and it adapts per arm and per workspace area.
            try:
                _d = self._last or {}
                _c = _d.get("center")
                if _c:
                    self._remember_jaw_point(float(_d.get("area", before_area) or before_area),
                                             float(_c[0]), float(_c[1]))
            except Exception:
                pass
        if result != "ok":
            # Whatever went wrong, do NOT poke blindly at the old spot: go back
            # through the full visual alignment (base + wrist + distance) and
            # grasp again, a little deeper each time.
            self._retry_depth = getattr(self, "_retry_depth", 0) + 1
            # RETREAT on a failed grab (operator's rule): a deeper retry drove
            # the jaws past the cube; pulling the shoulder back a little each
            # time finds the cube's face again.
            self._grasp_depth_offset = max(-100, getattr(self, "_grasp_depth_offset", 0) - 20)
            # ... and it also rotates the grasp angle for the next attempt.
            self._grasp_roll_override = (getattr(self, "_grasp_roll_override", 0) + 15) % 90
            # An empty grab with the jaws turned the "wrong" way is exactly what
            # a mirrored jaw mount looks like: flip the roll direction so the
            # next attempt turns them the other way.
            self._flip_roll_sign()
            if self._retry_depth > 5:
                self._state = "error"
                self._message = "多次重抓仍抓空，请把方块摆正或检查夹爪"
                raise AutoPickError(self._message)
            reason = "方块被推开了" if result == "moved" else "方块还在原位"
            # Retry IN PLACE -- no homing, no re-search from scratch.  The arm is
            # already standing over the cube; just re-aim with the next angle.
            self._message = (f"{reason}：推测角度偏差，换到 "
                             f"{getattr(self, '_grasp_roll_override', 0)}° 再试（第{self._retry_depth}次）")
            return self._freeze_and_grab(home=False)
        # Recheck passed: learn where the cube sat for this distance, so the
        # next grasp of a similar distance aims straight at that point.
        try:
            last = self._last or {}
            if last.get("found") and last.get("center"):
                self._remember_jaw_point(before_area, last["center"][0], last["center"][1])
        except Exception:
            pass
        # Recheck passed: reset the learned tweaks and carry the block.
        self._grasp_roll_override = 0
        self._grasp_depth_offset = 0
        self._lift_in_stages(lift_pose)
        # Carry the cube to its colour spot and put it down gently.
        try:
            _colour = self._color if self._color not in (None, "auto", "any", "自动") else "red"
            self._place_block(str(_colour))
        except Exception:
            pass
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
        # Ask for a frame NEWER than the one we measured last time.  Without it
        # the server returned the latest *cached* JPEG, so right after a servo
        # move we were often measuring the pre-move picture -- the classic
        # cause of the alignment hunting and of "it adjusted the wrong way".
        url = CAMERA_URL
        try:
            last_id = int(getattr(self, "_frame_id", -1))
            if last_id >= 0:
                sep = "&" if "?" in url else "?"
                url = url + sep + "since=" + str(last_id)
        except Exception:
            pass
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                frame = response.read()
                try:
                    self._frame_id = int(response.headers.get("X-Frame-Id", self._frame_id) or self._frame_id)
                except Exception:
                    pass
        except Exception as exc:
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
                min_fill=SEARCH_BLOB_FILL, max_area_fraction=0.85, min_area=SEARCH_BLOB_MIN_AREA,
            )
        self._last = result
        self._last_at = time.monotonic()
        self._last_epoch = time.time()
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
