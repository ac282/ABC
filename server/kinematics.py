"""Kinematics for the six-axis AXIS A6 reference arm.

World convention (three.js compatible):
    +X = forward, +Y = up, +Z = right.

The chain is J1 yaw (Y), J2 shoulder pitch (Z), J3 elbow pitch (Z),
J4 forearm roll (Y), J5 wrist pitch (Z), J6 tool roll (Y).
All lengths are metres internally; the API speaks millimetres.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import math
from typing import Iterable

import numpy as np


DEG = math.pi / 180.0
RAD = 180.0 / math.pi


@dataclass(frozen=True)
class ArmGeometry:
    base_height: float = 0.165
    link_1: float = 0.310
    link_2: float = 0.285
    wrist_offset: float = 0.048
    flange_offset: float = 0.066
    tool_length: float = 0.112

    def as_dict(self) -> dict:
        return {k: round(v * 1000, 1) for k, v in asdict(self).items()}


GEOMETRY = ArmGeometry()

JOINT_NAMES = ("J1", "J2", "J3", "J4", "J5", "J6")
JOINT_LABELS = (
    "底座旋转",
    "大臂俯仰",
    "小臂俯仰",
    "腕部回旋",
    "腕部俯仰",
    "末端旋转",
)
JOINT_LIMITS = (
    (-170.0, 170.0),
    (-110.0, 110.0),
    (-145.0, 145.0),
    (-180.0, 180.0),
    (-125.0, 125.0),
    (-330.0, 330.0),
)
MAX_JOINT_SPEED = (110.0, 95.0, 105.0, 210.0, 190.0, 260.0)  # deg / s at 100 %
HOME_JOINTS = (0.0, -30.0, 70.0, 0.0, 48.0, 0.0)
PARK_JOINTS = (28.0, -42.0, 84.0, 0.0, 38.0, 0.0)
READY_JOINTS = (30.0, -5.0, 60.0, 25.0, 70.0, 0.0)

LIMITS_RAD = tuple((lo * DEG, hi * DEG) for lo, hi in JOINT_LIMITS)


def _ry(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    m = np.eye(4)
    m[0, 0], m[0, 2] = c, s
    m[2, 0], m[2, 2] = -s, c
    return m


def _rz(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    m = np.eye(4)
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    return m


def _translate(y: float) -> np.ndarray:
    m = np.eye(4)
    m[1, 3] = y
    return m


def fk_frames(joints_deg: Iterable[float], geometry: ArmGeometry = GEOMETRY) -> list[np.ndarray]:
    """Return world transforms at each joint pivot plus the TCP.

    Index 0 is the fixed base; 1..6 are the joint pivots after their rotation;
    index 7 is the tool centre point.
    """
    q = [float(v) * DEG for v in joints_deg]
    g = geometry
    frames: list[np.ndarray] = [np.eye(4)]
    m = np.eye(4)

    m = m @ _ry(q[0])
    frames.append(m.copy())
    m = m @ _translate(g.base_height)
    m = m @ _rz(q[1])
    frames.append(m.copy())
    m = m @ _translate(g.link_1)
    m = m @ _rz(q[2])
    frames.append(m.copy())
    m = m @ _translate(g.link_2)
    m = m @ _ry(q[3])
    frames.append(m.copy())
    m = m @ _translate(g.wrist_offset)
    m = m @ _rz(q[4])
    frames.append(m.copy())
    m = m @ _translate(g.flange_offset)
    m = m @ _ry(q[5])
    frames.append(m.copy())
    m = m @ _translate(g.tool_length)
    frames.append(m.copy())
    return frames


def fk(joints_deg: Iterable[float], geometry: ArmGeometry = GEOMETRY) -> tuple[np.ndarray, np.ndarray]:
    """Forward kinematics. Returns (position in metres, rotation matrix 3x3)."""
    tcp = fk_frames(joints_deg, geometry)[-1]
    return tcp[:3, 3].copy(), tcp[:3, :3].copy()


def rotation_from_rpy(rpy_deg: Iterable[float]) -> np.ndarray:
    rx, ry, rz = [float(v) * DEG for v in rpy_deg]
    return _rz(rz)[:3, :3] @ _ry(ry)[:3, :3] @ _rz(0)[:3, :3] @ _rot_x(rx)


def _rot_x(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=float)


def rpy_from_rotation(r: np.ndarray) -> tuple[float, float, float]:
    """Extract R = Rz(rz) Ry(ry) Rx(rx) Euler angles in degrees."""
    sy = max(-1.0, min(1.0, -float(r[2, 0])))
    ry = math.asin(sy)
    cy = math.cos(ry)
    if abs(cy) > 1e-7:
        rx = math.atan2(float(r[2, 1]), float(r[2, 2]))
        rz = math.atan2(float(r[1, 0]), float(r[0, 0]))
    else:
        # Gimbal lock fallback: fold the roll into the yaw.
        rx = 0.0
        rz = math.atan2(-float(r[0, 1]), float(r[1, 1]))
    return rx * RAD, ry * RAD, rz * RAD


def tool_axis(joints_deg: Iterable[float]) -> list[float]:
    _, r = fk(joints_deg)
    return [round(float(v), 4) for v in r[:, 1]]


def _vec_from_skew(r: np.ndarray) -> np.ndarray:
    return np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]]) * 0.5


def _rotation_error(target: np.ndarray, current: np.ndarray) -> np.ndarray:
    delta = target @ current.T
    cos_angle = max(-1.0, min(1.0, (float(np.trace(delta)) - 1.0) / 2.0))
    angle = math.acos(cos_angle)
    if angle < 1e-8:
        return np.zeros(3)
    axis = _vec_from_skew(delta) / math.sin(angle)
    return axis * angle


def _clip_joints(q: np.ndarray) -> np.ndarray:
    for i, (lo, hi) in enumerate(LIMITS_RAD):
        q[i] = min(hi, max(lo, q[i]))
    return q


def _pose_error(q: np.ndarray, target_pos: np.ndarray, target_rot: np.ndarray) -> tuple[np.ndarray, float, float]:
    pos, rot = fk(np.asarray(q) * RAD)
    dp = target_pos - pos
    dr = _rotation_error(target_rot, rot)
    return np.concatenate([dp, dr]), float(np.linalg.norm(dp)), float(np.linalg.norm(dr))


def _numeric_jacobian(q: np.ndarray, target_rot: np.ndarray | None = None) -> np.ndarray:
    base_pos, base_rot = fk(q * RAD)
    jac = np.zeros((6, 6))
    eps = 1e-5
    for i in range(6):
        qp = q.copy()
        qp[i] += eps
        pos, rot = fk(qp * RAD)
        jac[:3, i] = (pos - base_pos) / eps
        delta_rot = rot @ base_rot.T
        jac[3:, i] = _vec_from_skew(delta_rot) / eps
    return jac


def solve_ik(
    target_pos_m: Iterable[float],
    target_rot: np.ndarray,
    seed_deg: Iterable[float],
    geometry: ArmGeometry = GEOMETRY,
) -> dict:
    """Damped least-squares IK with joint-limit clipping and retries.

    Returns a dictionary with the best joint solution and residual errors.
    """
    target_pos = np.asarray(list(target_pos_m), dtype=float)
    target_rot = np.asarray(target_rot, dtype=float)
    seed = _clip_joints(np.asarray(list(seed_deg), dtype=float) * DEG)

    starts = [seed, np.array([v * DEG for v in HOME_JOINTS])]
    # A small deterministic spread handles elbow flips without random UI results.
    rng = np.random.default_rng(42)
    for _ in range(4):
        starts.append(_clip_joints(rng.uniform(-1.0, 1.0, 6)))

    best_q = seed.copy()
    best_err = (1e9, 1e9, 1e9)
    for start in starts:
        q = start.copy()
        for _ in range(240):
            err, pos_err, rot_err = _pose_error(q, target_pos, target_rot)
            if pos_err < 0.0004 and rot_err < 0.006:
                break
            jac = _numeric_jacobian(q, target_rot)
            # Orientation is weighted slightly lower than position for stable jogging.
            weights = np.array([1.0, 1.0, 1.0, 0.72, 0.72, 0.72])
            jw = jac * weights[:, None]
            ew = err * weights
            damping = 0.018
            lhs = jw @ jw.T + np.eye(6) * damping ** 2
            try:
                delta = jw.T @ np.linalg.solve(lhs, ew)
            except np.linalg.LinAlgError:
                break
            # Bound a single update so the solver cannot jump through a singularity.
            max_step = float(np.max(np.abs(delta)))
            if max_step > 0.28:
                delta *= 0.28 / max_step
            q = _clip_joints(q + delta)
        err, pos_err, rot_err = _pose_error(q, target_pos, target_rot)
        score = pos_err + rot_err * 0.22
        if score < best_err[2]:
            best_q = q.copy()
            best_err = (pos_err, rot_err, score)
        if best_err[0] < 0.0005 and best_err[1] < 0.008:
            break

    pos, rot = fk(best_q * RAD)
    rx, ry, rz = rpy_from_rotation(rot)
    return {
        "joints": [round(float(v) * RAD, 3) for v in best_q],
        "position": [round(float(v) * 1000, 3) for v in pos],
        "rotation": np.round(rot, 6).tolist(),
        "rpy": [round(rx, 3), round(ry, 3), round(rz, 3)],
        "positionErrorMm": round(best_err[0] * 1000, 3),
        "orientationErrorDeg": round(best_err[1] * RAD, 3),
        "converged": bool(best_err[0] < 0.0015 and best_err[1] < 0.02),
    }


def pose_from_joints(joints_deg: Iterable[float]) -> dict:
    pos, rot = fk(joints_deg)
    rx, ry, rz = rpy_from_rotation(rot)
    return {
        "x": round(float(pos[0]) * 1000, 3),
        "y": round(float(pos[1]) * 1000, 3),
        "z": round(float(pos[2]) * 1000, 3),
        "rx": round(rx, 3),
        "ry": round(ry, 3),
        "rz": round(rz, 3),
    }


def workspace_samples(count: int = 600) -> list[list[float]]:
    """A deterministic cloud for the twin's reach envelope."""
    rng = np.random.default_rng(7)
    points: list[list[float]] = []
    for _ in range(count):
        q = [rng.uniform(lo, hi) for lo, hi in JOINT_LIMITS]
        p, _ = fk(q)
        if p[1] > -0.02:
            points.append([round(float(p[0]) * 1000, 1), round(float(p[1]) * 1000, 1), round(float(p[2]) * 1000, 1)])
    return points
