"""Supervisory controller for the AXIS A6 arm.

The controller owns one shared state for the motion model, the serial link,
safety interlocks, and program playback. It never auto-generates a hardware
motion command. The only bytes that leave the process are operator actions
(enable / move / stop), and only when the selected protocol is writable.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import math
import threading
import time
from typing import Any
from uuid import uuid4

import numpy as np

from .config import ProgramStore, SettingsStore
from .kinematics import (
    DEG,
    GEOMETRY,
    HOME_JOINTS,
    JOINT_LABELS,
    JOINT_LIMITS,
    JOINT_NAMES,
    MAX_JOINT_SPEED,
    PARK_JOINTS,
    RAD,
    READY_JOINTS,
    pose_from_joints,
    rotation_from_rpy,
    solve_ik,
)
from .protocols import PROTOCOLS, encode_command, parse_feedback
from .serial_link import MultiMirroredSerial, SerialLink, list_serial_ports


CST = timezone(timedelta(hours=8))


class RobotError(Exception):
    def __init__(self, message: str, status_code: int = 409, detail: Any = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail


def _now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="milliseconds")


def _clock() -> str:
    return datetime.now(CST).strftime("%H:%M:%S.%f")[:-3]


def _round_list(values, digits: int = 2) -> list[float]:
    return [round(float(value), digits) for value in values]


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


# Bus servos hunt when frames arrive faster than the servo's own 20 ms timer, or
# when two clients keep re-sending the same target.  Pace consecutive frames and
# drop channels that are already at the requested pulse, so the arm holds still
# instead of buzzing in place.
BUS_MIN_INTERVAL_S = 0.055
BUS_DEADBAND_US = 2


class RobotController:
    def __init__(self, settings: SettingsStore, programs: ProgramStore):
        self.settings = settings
        self.programs = programs
        self._lock = threading.RLock()
        self._log_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop_hz = 0.0
        self._last_tick = time.perf_counter()
        self._tick_count = 0
        self._started_at = time.time()
        self._seq = 0

        self._logs: deque[dict] = deque(maxlen=800)
        self._log_id = 0

        self.joints = np.array(self._setting_joints("readyJoints", READY_JOINTS), dtype=float)
        self.target = self.joints.copy()
        self.velocity = np.zeros(6)
        self.gripper_position = 68.0
        self.gripper_target = 68.0
        self.servo_pulses = [1500] * 6
        self.bus_last_time_ms = 800
        self.bus_last_command_at = None
        self.speed_override = float(settings.get()["motion"].get("speedOverride", 42))
        self.estop = False
        self.mode = "simulation"
        self.protocol = "monitor"
        self.link_open = False
        self.drive_enabled = True
        self.feedback_seen = False
        self.last_feedback_at: float | None = None
        self.feedback_joints: list[float] | None = None
        self.device_hint = {
            "chip": None,
            "bootSeen": False,
            "firmwareReady": False,
            "lastLine": None,
            "updatedAt": None,
            "busTrafficSeen": False,
            "busFrames": 0,
            "lastBusCommand": None,
            "busUpdatedAt": None,
            "lastResetAt": None,
        }
        self._repl_ready = False
        self._reset_recovery_active = False
        self._last_send_target: list[float] | None = None
        self._last_send_at = 0.0
        self.program: dict[str, Any] | None = None
        self._program_phase_started = 0.0
        self._program_segment_start = self.joints.copy()
        self._last_program_target: np.ndarray | None = None
        self.last_error: str | None = None
        self.serial = MultiMirroredSerial(
            SerialLink(self.log, self._handle_serial_line),
            [SerialLink(lambda *_args: None, lambda *_args: None) for _ in range(5)],
        )
        self._connect_port: str | None = None
        self._connect_baud = 115200
        self.log("info", "system", "控制服务已启动 · 数字孪生使用运动学模型姿态")
        self.log("warn", "hardware", "安全策略：连接后默认只读，不自动发送任何握手或运动指令")

    # ------------------------------------------------------------------ basics
    def _setting_joints(self, key: str, fallback) -> list[float]:
        configured = self.settings.get().get("motion", {}).get(key, fallback)
        if isinstance(configured, list) and len(configured) == 6:
            return [float(v) for v in configured]
        return list(fallback)

    def log(self, level: str, source: str, message: str) -> None:
        with self._log_lock:
            self._log_id += 1
            entry = {
                "id": self._log_id,
                "ts": _now_iso(),
                "time": _clock(),
                "level": level,
                "source": source,
                "message": message,
            }
            self._logs.append(entry)

    def logs_since(self, after_id: int = 0, limit: int = 200) -> list[dict]:
        with self._log_lock:
            return [dict(item) for item in list(self._logs) if item["id"] > after_id][-limit:]

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="motion-loop", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)
        self.serial.close()

    # ------------------------------------------------------------- connection
    def ports(self) -> list[dict]:
        return list_serial_ports()

    def auto_connect(self) -> dict:
        cfg = self.settings.get()["device"]
        if not cfg.get("autoConnect", True):
            self.log("info", "hardware", "自动连接已关闭 · 以仿真模式启动")
            return {"connected": False, "reason": "autoConnect disabled"}
        ports = self.ports()
        if not ports:
            self.log("info", "hardware", "未发现串口设备 · 使用仿真机械臂")
            return {"connected": False, "reason": "no serial ports"}
        wanted = str(cfg.get("port") or "auto")
        selected = None
        if wanted != "auto":
            selected = next((p for p in ports if p["device"].lower() == wanted.lower()), None)
        if selected is None:
            # Prefer a CH340 / known USB-UART, otherwise the first enumerated port.
            selected = next(
                (
                    p for p in ports
                    if any(token in (p.get("description") or p.get("hwid") or "").upper() for token in ("CH340", "CP210", "FTDI", "USB-SERIAL", "USB SERIAL"))
                ),
                ports[0],
            )
        self.log("info", "hardware", f"发现串口 {selected['device']} · {selected.get('description', '')}")
        result = self.connect(
            selected["device"],
            int(cfg.get("baudrate", 115200)),
            str(cfg.get("protocol", "monitor")),
        )
        return result

    def connect(
        self,
        port: str,
        baudrate: int,
        protocol: str,
        mirror_port: str | None = None,
        mirror_ports: list[str] | None = None,
    ) -> dict:
        if protocol not in PROTOCOLS:
            raise RobotError(f"未知协议 {protocol}", 400)
        if self.program and self.program.get("status") in ("running", "paused"):
            self.stop_program(silent=True)
        if self.mode == "hardware" and self.link_open and self.drive_enabled:
            self._send_command("stop", {"reason": "reconnect"})
            self.log("warn", "safety", "切换链路前已发送停止指令")
        with self._lock:
            self.link_open = False
        self.serial.close()
        requested_mirrors = list(mirror_ports or [])
        if mirror_port:
            requested_mirrors.append(mirror_port)
        opened = self.serial.open(port, baudrate, mirror_ports=requested_mirrors)
        if not opened.get("ok"):
            with self._lock:
                self.link_open = False
                self.mode = "simulation"
                self.drive_enabled = True
                self.last_error = opened.get("error")
                self.protocol = "monitor"
            self.log("error", "hardware", f"串口打开失败，孪生继续运行：{opened.get('error')}")
            return {"ok": False, "error": opened.get("error"), "mode": "simulation"}
        with self._lock:
            self.link_open = True
            self.protocol = protocol
            self.mode = "monitor" if protocol == "monitor" else "hardware"
            self.drive_enabled = protocol == "monitor"
            self._connect_port = port
            self._connect_baud = int(baudrate)
            self.last_error = None
            self.feedback_seen = False
            self.last_feedback_at = None
            self.device_hint = {
                "chip": None,
                "bootSeen": False,
                "firmwareReady": False,
                "lastLine": None,
                "updatedAt": None,
                "busTrafficSeen": False,
                "busFrames": 0,
                "lastBusCommand": None,
                "busUpdatedAt": None,
                "lastResetAt": None,
            }
            writable = PROTOCOLS[protocol].get("writable", False)
        if writable:
            self.log("warn", "safety", "可写协议已选择 · 物理输出保持关闭，需手动使能")
        else:
            self.log("ok", "safety", "只读监听链路已建立 · 运动仅作用于数字孪生")
        if protocol == "micropython":
            self._enter_micropython_repl()
            # The factory firmware's servo timer keeps the last PWM pulse even
            # while its main loop is paused. Release all servos before the
            # operator enables output so a previous strained pose cannot buzz
            # or stall just from plugging the arm in.
            if self.mode == "hardware" and self.link_open:
                self._send_command("stop", {"reason": "connect-safe"})
        return {"ok": True, "mode": self.mode, "protocol": protocol}

    def disconnect(self) -> dict:
        with self._lock:
            was_hardware = self.mode == "hardware"
            if was_hardware and self.link_open and self.drive_enabled:
                self._send_command("stop", {"reason": "disconnect"})
                self.log("warn", "safety", "断开链路前已发送停止指令")
            self.link_open = False
            self.serial.close()
            self.mode = "simulation"
            self.protocol = "monitor"
            self.drive_enabled = True
            self._last_send_target = None
            if self.program and self.program.get("status") in ("running", "paused"):
                self.stop_program(silent=True)
        if was_hardware:
            self.log("warn", "safety", "硬件链路已断开 · 物理输出关闭")
        self.log("info", "hardware", "串口已断开 · 切换为仿真模式")
        return {"ok": True, "mode": "simulation"}

    def restore_firmware(self) -> dict:
        if self.protocol != "micropython" or not self.link_open:
            raise RobotError("当前不是 MicroPython REPL 直控模式", 409)
        self.serial.send("machine.reset()", line_ending="\r\n")
        self.log("warn", "repl", "已发送 machine.reset()，正在重启 ESP32 并恢复原固件")
        time.sleep(0.5)
        self.serial.close()
        with self._lock:
            self.link_open = False
            self._repl_ready = False
            self.mode = "simulation"
            self.protocol = "monitor"
            self.drive_enabled = True
            self.servo_pulses = [1500] * 6
            self.joints = np.array(READY_JOINTS, dtype=float)
            self.target = self.joints.copy()
            self.gripper_position = 68.0
            self.gripper_target = 68.0
        self.log("ok", "repl", "ESP32 已重启 · 原固件恢复，控制服务回到桌面仿真模式")
        return {"ok": True, "mode": "simulation"}

    # ------------------------------------------------------------------ safety
    def _assert_motion_ready(self) -> None:
        if self.estop:
            raise RobotError("急停已锁定，先解除急停再运动", 409)
        if self.mode == "hardware" and not self.drive_enabled:
            raise RobotError("物理输出未使能，先开启伺服使能", 409)
        if self.program and self.program.get("status") == "running":
            raise RobotError("程序运行中，暂停或停止程序后再手动控制", 409)

    def _assert_axis_control_available(self) -> None:
        if self.mode == "hardware" and self.protocol == "micropython":
            raise RobotError(
                "当前是 MicroPython REPL 夹爪直控，轴向运动尚未映射。请保持夹爪模式，或恢复原固件后使用原协议。",
                409,
            )

    def _enter_micropython_repl(self) -> None:
        """Interrupt the factory loop and expose the running servo runtime.

        The ESP32 runs factory.z_main on boot. The USB UART is its MicroPython
        REPL, not the UART2 command channel. Interrupting the loop preserves the
        already-running 20 ms servo timer and the Z.servo object, so the host
        can issue direct gripper calls over the REPL.
        """
        self._repl_ready = False
        self._bootstrapping_factory = False
        self.log("info", "repl", "正在接管 MicroPython REPL；将暂停设备原固件循环（仅夹爪）")
        time.sleep(2.8)
        for _ in range(3):
            self.serial.send_control(b"\x03", "REPL Ctrl-C")
            time.sleep(0.25)
        # Leave raw REPL if a previous tool left it there.
        self.serial.send_control(b"\x02", "REPL Ctrl-B")
        time.sleep(0.15)
        self.serial.send_control(b"\r\n", "REPL ENTER")
        time.sleep(0.25)
        # Some replacement ESP32 boards boot straight into the REPL instead of
        # running factory.z_main.  Without z_main the module has no uart/servo
        # globals and every parse_action call raises NameError.  Bootstrap the
        # factory runtime in a thread when those globals are absent.
        self._bootstrapping_factory = True
        self.serial.send(
            "import _thread, factory.z_main as Z; "
            "_thread.start_new_thread(Z.z_main, ()) if not hasattr(Z, 'uart') else None",
            line_ending="\r\n",
        )
        time.sleep(5.2)
        self._bootstrapping_factory = False
        self._send_command("enable", {})
        prepare_mirrors = getattr(self.serial, "prepare_mirrors", None)
        if callable(prepare_mirrors):
            prepare_mirrors(self.log)
        time.sleep(0.35)
        with self._lock:
            self.servo_pulses = [1500] * 6
            self.gripper_position = 40.0
            self.gripper_target = 40.0
        self._sync_twin_from_bus()
        self._repl_ready = True
        self.log("warn", "repl", "REPL 已接管：原固件动作循环暂停；UART2 总线与 3D 孪生同步")

    def _handle_device_reset(self) -> None:
        """Sync a physical ESP32 reset back into the twin and recover REPL."""
        with self._lock:
            self._repl_ready = False
            self.servo_pulses = [1500] * 6
            self.gripper_position = 40.0
            self.gripper_target = 40.0
            self.joints = np.zeros(6, dtype=float)
            self.target = self.joints.copy()
            self.device_hint["lastResetAt"] = _now_iso()
        self.log("warn", "repl", "检测到实机复位/重启 · 六路中位，数字孪生已同步复位")
        if self.mode == "hardware" and self.protocol == "micropython" and self.link_open:
            if not self._reset_recovery_active:
                self._reset_recovery_active = True
                threading.Thread(target=self._recover_repl_after_reset, daemon=True).start()

    def _recover_repl_after_reset(self) -> None:
        try:
            # Give the factory main loop time to finish its own servo init; then
            # interrupt it again so the bus API stays available to the console.
            time.sleep(1.6)
            if self.mode == "hardware" and self.protocol == "micropython" and self.link_open:
                self._enter_micropython_repl()
                self.log("ok", "repl", "实机复位后已自动重新接管 REPL")
        except Exception as exc:
            self.log("error", "repl", f"实机复位后重新接管失败：{exc}")
        finally:
            self._reset_recovery_active = False
        self.log("info", "repl", "恢复原固件：断开后给机械臂重新上电即可")

    # S1 is the base on PWM channel 0; S2..S6 are bus IDs 1..5. The vendor
    # parse_action writes the same frame to UART2 and to the PWM fallback, so
    # the frame index is the physical channel number.
    # The physical wrist order is pitch (S4), roll (S5); the twin's joint
    # order is J4 roll, J5 pitch, so S4/S5 are swapped deliberately.
    BUS_JOINT_MAP = {1: 0, 2: 1, 3: 2, 4: 4, 5: 3}
    BUS_SIGNS = {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0}
    BUS_DEG_PER_US = 0.135
    # A physical reset puts all six servos at 1500 us in a straight vertical
    # posture; the visual twin uses a zero-angle pose for the same reset.
    BUS_TWIN_OFFSETS = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def _bus_angle(self, channel: int, pulse: float) -> float:
        index = self.BUS_JOINT_MAP[channel]
        angle = self.BUS_TWIN_OFFSETS[index] + (
            (float(pulse) - 1500.0) * self.BUS_DEG_PER_US * self.BUS_SIGNS.get(channel, 1.0)
        )
        low, high = JOINT_LIMITS[index]
        return _clamp(angle, low, high)

    def _sync_twin_from_bus(self) -> None:
        """Map the last commanded bus pulses into the visual joint state."""
        with self._lock:
            joints = self.joints.copy()
            for channel, index in self.BUS_JOINT_MAP.items():
                joints[index] = self._bus_angle(channel, self.servo_pulses[channel - 1])
            # The physical arm has no independent tool-roll channel; J6 stays 0.
            joints[5] = 0.0
            self.joints = joints
            self.target = joints.copy()

    def set_gripper(self, action: str, value: float | None = None) -> dict:
        self._assert_motion_ready()
        action = str(action or "set").lower()
        if action not in ("open", "close", "set"):
            raise RobotError("夹爪动作必须为 open、close 或 set", 422)
        if action == "open":
            target = 100.0
        elif action == "close":
            target = 0.0
        else:
            if value is None:
                raise RobotError("夹爪开口度不能为空", 422)
            try:
                target = float(value)
            except (TypeError, ValueError):
                raise RobotError("夹爪开口度无效", 422) from None
            if not math.isfinite(target) or target < 0 or target > 100:
                raise RobotError("夹爪开口度必须在 0–100% 之间", 422)
        with self._lock:
            self.gripper_target = float(target)
        sent = None
        if self.mode == "hardware" and self.link_open and self.drive_enabled:
            sent = self._send_command("gripper", {"action": action, "value": target, "speed": self.speed_override})
            if not sent.get("ok"):
                with self._lock:
                    self.gripper_target = self.gripper_position
                raise RobotError(f"夹爪指令发送失败：{sent.get('error')}", 502)
        if sent and sent.get("ok"):
            pulse = 1200 if action == "open" else 1700 if action == "close" else int(round(1700 - target * 5))
            with self._lock:
                self.servo_pulses[5] = pulse
        label = "张开" if target >= 99.9 else "闭合" if target <= 0.1 else f"设定 {target:.0f}%"
        self.log("info", "gripper", f"夹爪{label} · 物理指令{'已发送' if sent and sent.get('ok') else '未发送'}")
        return self.state()

    def _bus_settle(self) -> None:
        """Keep consecutive bus frames apart so they cannot overlap on the wire."""
        with self._lock:
            last = self.bus_last_command_at or 0.0
        wait = BUS_MIN_INTERVAL_S - (time.time() - last)
        if 0 < wait < BUS_MIN_INTERVAL_S:
            time.sleep(wait)

    def _bus_effective(self, items: list[dict]) -> list[dict]:
        """Drop channels whose requested pulse is already (nearly) where it is."""
        with self._lock:
            current = list(self.servo_pulses)
        return [
            item for item in items
            if abs(int(item["pulse"]) - current[int(item["channel"]) - 1]) > BUS_DEADBAND_US
        ]

    def set_bus_servo(self, channel: int, pulse: int, time_ms: int = 600) -> dict:
        if self.mode != "hardware" or self.protocol != "micropython" or not self.link_open:
            raise RobotError("总线舵机控制需要 MicroPython REPL 直控链路", 409)
        self._assert_motion_ready()
        channel = int(channel)
        pulse = int(pulse)
        time_ms = int(time_ms)
        if channel < 1 or channel > 6:
            raise RobotError("总线舵机通道必须为 1–6", 422)
        if pulse < 500 or pulse > 2500:
            raise RobotError("总线脉宽必须在 500–2500 µs", 422)
        time_ms = _clamp(time_ms, 100, 5000)
        if not self._bus_effective([{"channel": channel, "pulse": pulse}]):
            return self.state()
        self._bus_settle()
        result = self._send_command("servo", {"channel": channel, "pulse": pulse, "timeMs": time_ms})
        if not result.get("ok"):
            raise RobotError(f"总线舵机指令发送失败：{result.get('error')}", 502)
        with self._lock:
            self.bus_last_time_ms = time_ms
            self.bus_last_command_at = time.time()
            self.servo_pulses[channel - 1] = pulse
            if channel == 6:
                value = _clamp((1700 - pulse) / 5.0, 0.0, 100.0)
                self.gripper_position = value
                self.gripper_target = value
            elif channel in self.BUS_JOINT_MAP:
                index = self.BUS_JOINT_MAP[channel]
                angle = self._bus_angle(channel, pulse)
                self.joints[index] = angle
                self.target[index] = angle
        names = ("底座", "大臂", "小臂", "腕俯仰", "腕旋转", "夹爪")
        self.log("info", "servo", f"S{channel} {names[channel - 1]} → {pulse} µs · {time_ms} ms")
        return self.state()

    def set_bus_servos(self, servos: list[dict], time_ms: int = 220) -> dict:
        if self.mode != "hardware" or self.protocol != "micropython" or not self.link_open:
            raise RobotError("总线舵机控制需要 MicroPython REPL 直控链路", 409)
        self._assert_motion_ready()
        items = []
        seen = set()
        for raw in servos or []:
            channel = int(raw.get("channel", 0))
            pulse = int(raw.get("pulse", 0))
            if channel < 1 or channel > 6:
                raise RobotError("总线舵机通道必须为 1–6", 422)
            if pulse < 500 or pulse > 2500:
                raise RobotError("总线脉宽必须在 500–2500 µs", 422)
            if channel in seen:
                continue
            seen.add(channel)
            items.append({"channel": channel, "pulse": pulse})
        if not items:
            raise RobotError("多轴指令至少需要一个通道", 422)
        time_ms = _clamp(int(time_ms), 80, 2000)
        items = self._bus_effective(items)
        if not items:
            return self.state()
        self._bus_settle()
        result = self._send_command("servos", {"servos": items, "timeMs": time_ms})
        if not result.get("ok"):
            raise RobotError(f"多轴总线指令发送失败：{result.get('error')}", 502)
        names = ("底座", "大臂", "小臂", "腕俯仰", "腕旋转", "夹爪")
        with self._lock:
            self.bus_last_time_ms = time_ms
            self.bus_last_command_at = time.time()
            for item in items:
                channel = item["channel"]
                pulse = item["pulse"]
                self.servo_pulses[channel - 1] = pulse
                if channel == 6:
                    value = _clamp((1700 - pulse) / 5.0, 0.0, 100.0)
                    self.gripper_position = value
                    self.gripper_target = value
                elif channel in self.BUS_JOINT_MAP:
                    index = self.BUS_JOINT_MAP[channel]
                    angle = self._bus_angle(channel, pulse)
                    self.joints[index] = angle
                    self.target[index] = angle
        channels = "/".join(f"S{item['channel']}" for item in sorted(items, key=lambda entry: entry["channel"]))
        self.log("info", "servo", f"多轴总线 {channels} · {time_ms} ms")
        return self.state()

    def stop_bus_servos(self) -> dict:
        if self.mode != "hardware" or self.protocol != "micropython" or not self.link_open:
            raise RobotError("总线舵机控制需要 MicroPython REPL 直控链路", 409)
        result = self._send_command("stop", {"reason": "operator-all"})
        if not result.get("ok"):
            raise RobotError(f"停止总线舵机失败：{result.get('error')}", 502)
        self.log("warn", "servo", "已发送总线停止帧 #255PDST!")
        return self.state()

    def set_speed(self, value: float) -> dict:
        value = float(value)
        if not math.isfinite(value):
            raise RobotError("速度参数无效", 422)
        with self._lock:
            self.speed_override = _clamp(value, 5.0, 100.0)
        self.log("info", "motion", f"速度倍率设为 {self.speed_override:.0f}%")
        return {"speed": self.speed_override}

    def enable_servo(self) -> dict:
        if self.estop:
            raise RobotError("急停锁定中，无法使能", 409)
        if self.mode != "hardware" or not self.link_open:
            raise RobotError("当前链路不可写；选择可写协议并建立连接后才能使能物理输出", 409)
        if self.protocol == "micropython":
            if not self._repl_ready:
                raise RobotError("MicroPython REPL 尚未就绪，重新连接后再试", 409)
            with self._lock:
                self.drive_enabled = True
            self.log("ok", "safety", "REPL 实机总线直控已使能 · 原固件动作循环仍暂停，S1–S6 舵机可操作")
            return {"enabled": True}
        with self._lock:
            self.drive_enabled = True
        result = self._send_command("enable", {"speed": self.speed_override})
        if not result.get("ok"):
            with self._lock:
                self.drive_enabled = False
            raise RobotError(f"使能命令发送失败：{result.get('error')}", 502)
        self.log("ok", "safety", "物理输出已使能 · 请在低速下确认实际动作")
        return {"enabled": True}

    def disable_servo(self) -> dict:
        with self._lock:
            self.drive_enabled = False
            self.target = self.joints.copy()
            self.gripper_target = self.gripper_position
            if self.program and self.program.get("status") in ("running", "paused"):
                self.program["status"] = "stopped"
                self.program["phase"] = "idle"
        if self.mode == "hardware" and self.link_open:
            self._send_command("disable", {"speed": 0})
        self.log("warn", "safety", "物理输出已关闭 · 目标冻结在当前位置")
        return {"enabled": False}

    def emergency_stop(self) -> dict:
        with self._lock:
            self.estop = True
            self.target = self.joints.copy()
            self.gripper_target = self.gripper_position
            self.drive_enabled = False
            if self.program:
                self.program["status"] = "stopped"
                self.program["phase"] = "idle"
                self.program["error"] = "急停中断"
        result = None
        if self.mode == "hardware" and self.link_open:
            result = self._send_command("stop", {"reason": "emergency"})
        self.log("error", "safety", "急停触发 · 运动目标已冻结" + (" · 停止指令已发送" if result and result.get("ok") else ""))
        return {"estop": True, "commandSent": bool(result and result.get("ok"))}

    def clear_emergency_stop(self) -> dict:
        if not self.estop:
            return {"estop": False}
        with self._lock:
            self.estop = False
            if self.mode == "hardware":
                self.drive_enabled = False
            else:
                self.drive_enabled = True
            self.target = self.joints.copy()
        self.log("warn", "safety", "急停已复位 · 物理输出保持关闭" if self.mode == "hardware" else "急停已复位 · 仿真可继续")
        return {"estop": False, "enabled": self.drive_enabled}

    # ------------------------------------------------------------------ motion
    def validate_joints(self, joints: list[float]) -> np.ndarray:
        if not isinstance(joints, (list, tuple)) or len(joints) != 6:
            raise RobotError("需要 6 个关节角度", 422)
        values = []
        for index, value in enumerate(joints):
            try:
                v = float(value)
            except (TypeError, ValueError):
                raise RobotError(f"J{index + 1} 角度无效", 422) from None
            if not math.isfinite(v):
                raise RobotError(f"J{index + 1} 角度无效", 422)
            low, high = JOINT_LIMITS[index]
            if v < low - 1e-6 or v > high + 1e-6:
                raise RobotError(f"J{index + 1} 超出限位（{low:g}° ~ {high:g}°）", 422)
            values.append(v)
        return np.array(values, dtype=float)

    def move_joints(self, joints: list[float], speed: float | None = None) -> dict:
        self._assert_axis_control_available()
        self._assert_motion_ready()
        values = self.validate_joints(joints)
        with self._lock:
            if speed is not None:
                self.speed_override = _clamp(float(speed), 5.0, 100.0)
            self.target = values.copy()
            self._last_send_target = None
            self.log("info", "motion", "关节目标 → " + " / ".join(f"{v:.1f}°" for v in values))
        return self.state()

    def jog_joint(self, joint: int, delta: float) -> dict:
        self._assert_axis_control_available()
        self._assert_motion_ready()
        index = int(joint)
        if index < 1 or index > 6:
            raise RobotError("关节编号必须为 1–6", 422)
        delta = float(delta)
        if not math.isfinite(delta) or abs(delta) > 30:
            raise RobotError("单次点动范围为 ±30°", 422)
        with self._lock:
            target = self.target.copy()
            target[index - 1] = _clamp(target[index - 1] + delta, *JOINT_LIMITS[index - 1])
            if abs(target[index - 1] - self.target[index - 1]) < 1e-9:
                raise RobotError("已到达关节限位", 422)
            self.target = target
            self._last_send_target = None
        return self.state()

    def move_cartesian(self, pose: dict, speed: float | None = None) -> dict:
        self._assert_axis_control_available()
        self._assert_motion_ready()
        try:
            x = float(pose["x"])
            y = float(pose["y"])
            z = float(pose["z"])
            rx = float(pose.get("rx", 0.0))
            ry = float(pose.get("ry", 0.0))
            rz = float(pose.get("rz", 0.0))
        except (KeyError, TypeError, ValueError):
            raise RobotError("笛卡尔目标需要 x / y / z 及可选的 rx / ry / rz", 422) from None
        if not all(math.isfinite(v) for v in (x, y, z, rx, ry, rz)):
            raise RobotError("笛卡尔目标包含无效数值", 422)
        if x * x + y * y + z * z > 1400.0 ** 2 or y < -900:
            raise RobotError("目标超出工作空间", 422)
        with self._lock:
            seed = self.target.copy()
        rot = rotation_from_rpy((rx, ry, rz))
        solution = solve_ik((x / 1000, y / 1000, z / 1000), rot, seed)
        if not solution["converged"]:
            raise RobotError(
                "逆运动学无收敛解，目标可能不可达或姿态奇异",
                422,
                {
                    "positionErrorMm": solution["positionErrorMm"],
                    "orientationErrorDeg": solution["orientationErrorDeg"],
                },
            )
        joints = solution["joints"]
        with self._lock:
            if speed is not None:
                self.speed_override = _clamp(float(speed), 5.0, 100.0)
            self.target = np.array(joints, dtype=float)
            self._last_send_target = None
            self.log("info", "motion", f"笛卡尔目标 → X{x:.1f} Y{y:.1f} Z{z:.1f} mm")
        return {"state": self.state(), "ik": solution}

    def jog_cartesian(self, axis: str, delta: float) -> dict:
        self._assert_axis_control_available()
        self._assert_motion_ready()
        axis = str(axis).lower()
        if axis not in ("x", "y", "z", "rx", "ry", "rz"):
            raise RobotError("坐标轴必须为 x/y/z/rx/ry/rz", 422)
        delta = float(delta)
        if not math.isfinite(delta) or abs(delta) > 30:
            raise RobotError("单次点动范围超限", 422)
        with self._lock:
            seed = self.target.copy()
        pose = pose_from_joints(seed)
        pose[axis] = float(pose[axis]) + delta
        return self.move_cartesian(pose)

    def go_to_preset(self, name: str) -> dict:
        presets = {
            "home": self._setting_joints("homeJoints", HOME_JOINTS),
            "park": self._setting_joints("parkJoints", PARK_JOINTS),
            "ready": self._setting_joints("readyJoints", READY_JOINTS),
        }
        if name not in presets:
            raise RobotError("未知预置位", 404)
        self._assert_motion_ready()
        values = self.validate_joints(presets[name])
        if self.mode == "hardware" and self.link_open and self.protocol == "micropython":
            joint_channels = {0: 1, 1: 2, 2: 3, 4: 4, 3: 5}
            pulses = []
            for channel in range(1, 7):
                if channel == 6:
                    pulses.append(int(self.servo_pulses[5]))
                    continue
                index = next((j for j, ch in joint_channels.items() if ch == channel), None)
                if index is None:
                    pulses.append(1500)
                    continue
                sign = self.BUS_SIGNS.get(channel, 1.0)
                pulse = int(round(1500.0 + values[index] / (self.BUS_DEG_PER_US * sign)))
                pulses.append(max(500, min(2500, pulse)))
            self.log("info", "motion", f"前往预置位：{name.upper()} · REPL 总线映射")
            return self.set_bus_servos(
                [{"channel": channel, "pulse": pulses[channel - 1]} for channel in range(1, 7)],
                1000,
            )
        self._assert_axis_control_available()
        with self._lock:
            self.target = values.copy()
            self._last_send_target = None
        self.log("info", "motion", f"前往预置位：{name.upper()}")
        return self.state()

    def stop_motion(self) -> dict:
        with self._lock:
            self.target = self.joints.copy()
            self._last_send_target = None
            if self.program and self.program.get("status") in ("running", "paused"):
                self.program["status"] = "stopped"
                self.program["phase"] = "idle"
        if self.mode == "hardware" and self.link_open:
            self._send_command("stop", {"reason": "operator"})
        self.log("warn", "motion", "已请求平滑停止")
        return self.state()

    # ----------------------------------------------------------------- programs
    def start_program(self, program_id: str) -> dict:
        self._assert_axis_control_available()
        if self.estop:
            raise RobotError("急停锁定中，无法启动程序", 409)
        if self.mode == "hardware" and not self.drive_enabled:
            raise RobotError("物理输出未使能，无法启动程序", 409)
        program = self.programs.get(program_id)
        if not program:
            raise RobotError("程序不存在", 404)
        steps = [step for step in program.get("steps", []) if step.get("enabled", True)]
        if not steps:
            raise RobotError("程序没有启用的步骤", 422)
        for index, step in enumerate(steps):
            self.validate_joints(step.get("joints", []))
        with self._lock:
            self.program = {
                "id": program["id"],
                "name": program["name"],
                "steps": steps,
                "index": 0,
                "status": "running",
                "phase": "moving",
                "paused": False,
                "startedAt": time.time(),
                "error": None,
                "progress": 0.0,
                "total": len(steps),
            }
            self._apply_program_step(0)
        self.log("ok", "program", f"开始运行「{program['name']}」· {len(steps)} 步")
        return self.state()

    def pause_program(self) -> dict:
        with self._lock:
            if not self.program or self.program.get("status") != "running":
                raise RobotError("当前没有运行中的程序", 409)
            self.program["status"] = "paused"
            self.program["paused"] = True
            self.program["phase"] = "paused"
            self.target = self.joints.copy()
        self.log("info", "program", "程序已暂停")
        return self.state()

    def resume_program(self) -> dict:
        with self._lock:
            if not self.program or self.program.get("status") != "paused":
                raise RobotError("当前没有已暂停的程序", 409)
            self.program["status"] = "running"
            self.program["paused"] = False
            self.program["phase"] = "moving"
            index = self.program.get("index", 0)
            step = self.program["steps"][index]
            self.target = self.validate_joints(step["joints"]).copy()
            self._program_segment_start = self.joints.copy()
            self._program_phase_started = time.perf_counter()
        self.log("info", "program", "程序继续运行")
        return self.state()

    def stop_program(self, silent: bool = False) -> dict:
        with self._lock:
            if not self.program:
                if silent:
                    return self.state()
                raise RobotError("当前没有程序", 409)
            self.program["status"] = "stopped"
            self.program["phase"] = "idle"
            self.target = self.joints.copy()
        if not silent:
            self.log("warn", "program", "程序已停止")
        return self.state()

    def _apply_program_step(self, index: int) -> None:
        if not self.program:
            return
        step = self.program["steps"][index]
        self.target = self.validate_joints(step["joints"]).copy()
        self._program_segment_start = self.joints.copy()
        self._last_program_target = self.target.copy()
        self._program_phase_started = time.perf_counter()
        self.program["index"] = index
        self.program["phase"] = "moving"
        self._last_send_target = None
        self.log("info", "program", f"步骤 {index + 1}/{self.program['total']} · {step.get('name', '未命名')}")

    def _update_program(self, now: float) -> None:
        program = self.program
        if not program or program.get("status") != "running":
            return
        total = program["total"]
        index = program["index"]
        step = program["steps"][index]
        phase = program["phase"]
        if phase == "moving":
            with self._lock:
                target = self.target.copy()
            target = np.array(step["joints"], dtype=float)
            distance = float(np.max(np.abs(self.joints - target)))
            if distance < 0.18:
                self.joints = target
                program["phase"] = "dwell"
                self._program_phase_started = now
                self.log("info", "program", f"到位 · {step.get('name', '')}")
                return
            start = self._program_segment_start
            total_dist = float(np.max(np.abs(start - target)))
            if total_dist > 1e-6:
                progress = _clamp(1.0 - distance / total_dist, 0.0, 1.0)
                program["progress"] = round((index + progress) / total * 100, 1)
        elif phase == "dwell":
            if now - self._program_phase_started >= float(step.get("dwell", 0.2)):
                if index + 1 >= total:
                    program["status"] = "completed"
                    program["phase"] = "complete"
                    program["progress"] = 100.0
                    self.target = self.joints.copy()
                    self.log("ok", "program", f"程序「{program['name']}」运行完成")
                else:
                    self._apply_program_step(index + 1)

    # -------------------------------------------------------------- serial i/o
    def _handle_serial_line(self, line: str) -> None:
        text = line.strip()
        if text:
            boot_markers = ("rst:0x", "boot:0x", "entry 0x", "main init ok", "configsip:", "load:0x3fff")
            if any(marker in text for marker in boot_markers):
                now_iso = _now_iso()
                was_ready = self.device_hint.get("firmwareReady", False)
                with self._lock:
                    self.device_hint.update(
                        {
                            "chip": "ESP32" if ("boot:0x" in text or "entry 0x" in text or "ESP32" in text) else self.device_hint.get("chip") or "ESP32",
                            "bootSeen": True,
                            "lastLine": text[:180],
                            "updatedAt": now_iso,
                        }
                    )
                    if "main init ok" in text:
                        self.device_hint["firmwareReady"] = True
                if not was_ready and any(marker in text for marker in ("boot:0x", "entry 0x")):
                    self.log("info", "hardware", "识别到 ESP32 启动日志 · 固件正在初始化")
                if "main init ok" in text:
                    self.log("ok", "hardware", "设备固件启动完成 · 正在同步孪生状态")
                    if (
                        self._repl_ready
                        and self.protocol == "micropython"
                        and not self._bootstrapping_factory
                    ):
                        self._handle_device_reset()
            elif len(text) > 2:
                self.device_hint["lastLine"] = text[:180]
            # Passive detection of common serial-bus servo traffic. This does
            # not decode or transmit anything; it only makes the operator aware
            # that the device itself may be producing motion commands.
            if (text.startswith("#") and "P" in text) or "$DST!" in text:
                first = not self.device_hint.get("busTrafficSeen")
                with self._lock:
                    self.device_hint["busTrafficSeen"] = True
                    self.device_hint["busFrames"] = int(self.device_hint.get("busFrames") or 0) + 1
                    self.device_hint["lastBusCommand"] = text[:120]
                    self.device_hint["busUpdatedAt"] = _now_iso()
                if first:
                    self.log("warn", "hardware", "检测到设备主动输出总线舵机帧；只读监听不会阻止设备动作，请使用物理急停/断电")
        feedback = parse_feedback(line)
        if not feedback:
            return
        joints = feedback.get("joints")
        if isinstance(joints, list) and len(joints) == 6:
            try:
                values = [float(v) for v in joints]
            except (TypeError, ValueError):
                return
            if all(math.isfinite(v) for v in values) and all(
                lo - 5 <= v <= hi + 5 for v, (lo, hi) in zip(values, JOINT_LIMITS)
            ):
                with self._lock:
                    self.feedback_seen = True
                    self.last_feedback_at = time.time()
                    self.feedback_joints = values
                    if self.drive_enabled and self.mode == "hardware":
                        # Follow physical telemetry when the firmware reports it.
                        self.joints = np.array(values, dtype=float)
                self.log("rx", "feedback", "收到关节回传 · " + " / ".join(f"{v:.1f}°" for v in values))

    def _mark_serial_lost(self, error: str) -> None:
        if not self.link_open and self.mode == "simulation":
            return
        try:
            self.serial.close()
        except Exception:
            pass
        with self._lock:
            was_hardware = self.mode == "hardware"
            self.link_open = False
            self._repl_ready = False
            self.mode = "simulation"
            self.protocol = "monitor"
            self.drive_enabled = True
            self.device_hint["lastLine"] = ("串口失效: " + str(error))[:180]
            self.device_hint["updatedAt"] = _now_iso()
        if was_hardware:
            self.log("error", "serial", "串口链路已失效（可能是 USB 重新插拔或端口被占用）· 输出已切回仿真，请在链路设置重新连接")

    def _send_command(self, kind: str, payload: dict) -> dict:
        if self.mode == "monitor" or not self.link_open:
            return {"ok": False, "error": "只读链路不会发送指令"}
        custom = self.settings.get().get("customProtocol", {})
        try:
            if kind == "move":
                payload = dict(payload)
                payload.setdefault("pose", pose_from_joints(payload.get("joints", self.target)))
            if kind == "move":
                payload["speed"] = int(round(payload.get("speed", self.speed_override)))
            if kind == "gripper":
                payload = dict(payload)
                payload.setdefault("speed", int(round(self.speed_override)))
            self._seq += 1
            payload.setdefault("seq", self._seq)
            command = encode_command(self.protocol, kind, payload, custom)
        except ValueError as exc:
            self.log("error", "protocol", str(exc))
            return {"ok": False, "error": str(exc)}
        line_ending = "\r\n" if self.protocol == "micropython" else "\n"
        result = self.serial.send(command, line_ending=line_ending)
        if not result.get("ok"):
            error = str(result.get("error") or "")
            if any(
                token in error
                for token in (
                    "PermissionError",
                    "WriteFile",
                    "SerialTimeoutException",
                    "Write timeout",
                    "串口未连接",
                    "拒绝访问",
                )
            ):
                self._mark_serial_lost(error)
        return result

    def send_raw(self, command: str) -> dict:
        if not command or not command.strip():
            raise RobotError("指令不能为空", 422)
        if len(command) > 1000:
            raise RobotError("指令过长", 422)
        if self.mode == "monitor" or not self.link_open:
            raise RobotError("只读链路不会发送指令；请选择可写协议并重新连接", 409)
        if not self.drive_enabled:
            raise RobotError("物理输出未使能，手动指令已阻止", 409)
        line_ending = "\r\n" if self.protocol == "micropython" else "\n"
        result = self.serial.send(command.rstrip("\r\n"), line_ending=line_ending)
        if not result.get("ok"):
            error = str(result.get("error") or "")
            if any(
                token in error
                for token in (
                    "PermissionError",
                    "WriteFile",
                    "SerialTimeoutException",
                    "Write timeout",
                    "串口未连接",
                    "拒绝访问",
                )
            ):
                self._mark_serial_lost(error)
            raise RobotError(f"发送失败：{result.get('error')}", 502)
        return result

    # ------------------------------------------------------------------- loop
    def _loop(self) -> None:
        last = time.perf_counter()
        hz_window_start = last
        hz_count = 0
        while not self._stop_event.is_set():
            if self.link_open and not self.serial.is_open:
                self._mark_serial_lost("串口已断开")
            now = time.perf_counter()
            dt = min(now - last, 0.08)
            last = now
            with self._lock:
                if self.estop:
                    self.target = self.joints.copy()
                if self.program and self.program.get("status") in ("running", "paused"):
                    self._update_program(now)
                previous = self.joints.copy()
                delta = self.target - self.joints
                speed_scale = self.speed_override
                if self.program and self.program.get("status") == "running":
                    step = self.program["steps"][self.program["index"]]
                    speed_scale = min(self.speed_override, float(step.get("speed", self.speed_override)))
                max_speed = np.array(MAX_JOINT_SPEED) * (speed_scale / 100.0)
                max_step = max_speed * dt
                step = np.clip(delta, -max_step, max_step)
                self.joints = self.joints + step
                if np.max(np.abs(delta)) < 0.015:
                    self.joints = self.target.copy()
                self.velocity = (self.joints - previous) / max(dt, 1e-6)
                gripper_delta = self.gripper_target - self.gripper_position
                gripper_step = min(abs(gripper_delta), 105.0 * dt)
                self.gripper_position += math.copysign(gripper_step, gripper_delta) if gripper_step else 0.0
                if abs(self.gripper_target - self.gripper_position) < 0.15:
                    self.gripper_position = self.gripper_target
                physical = self.mode == "hardware" and self.drive_enabled and self.link_open
                if physical:
                    self._maybe_send_hardware_motion(now)
            hz_count += 1
            if now - hz_window_start >= 0.5:
                self._loop_hz = hz_count / (now - hz_window_start)
                hz_window_start = now
                hz_count = 0
            sleep = 0.02 - (time.perf_counter() - now)
            if sleep > 0:
                time.sleep(sleep)

    def _maybe_send_hardware_motion(self, now: float) -> None:
        if now - self._last_send_at < 0.09:
            return
        target = [round(float(v), 2) for v in self.target]
        if self._last_send_target is not None:
            diff = max(abs(a - b) for a, b in zip(target, self._last_send_target))
            if diff < 0.04:
                return
        speed_scale = self.speed_override
        if self.program and self.program.get("status") == "running":
            step = self.program["steps"][self.program["index"]]
            speed_scale = min(self.speed_override, float(step.get("speed", self.speed_override)))
        payload = {
            "joints": target,
            "speed": int(round(speed_scale)),
            "pose": pose_from_joints(target),
        }
        if self.protocol == "micropython":
            return
        result = self._send_command("move", payload)
        if result.get("ok"):
            self._last_send_target = target
            self._last_send_at = now

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        with self._lock:
            now = time.time()
            current = [round(float(v), 2) for v in self.joints]
            targets = [round(float(v), 2) for v in self.target]
            pose = pose_from_joints(current)
            target_pose = pose_from_joints(targets)
            mode = self.mode
            protocol = self.protocol
            link_open = self.link_open
            drive_enabled = self.drive_enabled
            estop = self.estop
            program = None
            if self.program:
                program = {
                    "id": self.program["id"],
                    "name": self.program["name"],
                    "index": self.program["index"],
                    "total": self.program["total"],
                    "status": self.program["status"],
                    "phase": self.program["phase"],
                    "paused": self.program["paused"],
                    "progress": self.program.get("progress", 0.0),
                    "error": self.program.get("error"),
                    "stepName": self.program["steps"][self.program["index"]].get("name", ""),
                    "stepSpeed": self.program["steps"][self.program["index"]].get("speed", self.speed_override),
                }
            serial_status = self.serial.status()
            feedback_age = round(now - self.last_feedback_at, 2) if self.last_feedback_at else None
            physical = mode == "hardware" and drive_enabled and link_open
            sync_source = "hardware" if (self.feedback_seen and feedback_age is not None and feedback_age < 1.5) else "model"
            writable = PROTOCOLS.get(protocol, {}).get("writable", False)
            velocity = [round(float(v), 2) for v in self.velocity]
            device_hint = dict(self.device_hint)
            gripper_position = round(float(self.gripper_position), 1)
            gripper_target = round(float(self.gripper_target), 1)
            gripper_delta = gripper_target - gripper_position
            if abs(gripper_delta) > 0.35:
                gripper_state = "moving"
            elif gripper_position >= 98:
                gripper_state = "open"
            elif gripper_position <= 2:
                gripper_state = "closed"
            else:
                gripper_state = "holding"
        connection = {
            "port": link_open and self._connect_port or None,
            "baudrate": self._connect_baud,
            "protocol": protocol,
            "protocolLabel": PROTOCOLS.get(protocol, {}).get("label", protocol),
            "open": bool(link_open),
            "mode": mode,
            "writable": bool(writable),
            "lastError": serial_status.get("lastError") or self.last_error,
            "bytesRx": serial_status.get("bytesRx", 0),
            "bytesTx": serial_status.get("bytesTx", 0),
            "lastRxAge": serial_status.get("lastRxAge"),
            "mirror": serial_status.get("mirror"),
            "mirrors": serial_status.get("mirrors", []),
        }
        return {
            "type": "state",
            "serverNow": _now_iso(),
            "serverEpochMs": int(time.time() * 1000),
            "uptime": round(now - self._started_at, 1),
            "loopHz": round(self._loop_hz, 1),
            "connection": connection,
            "mode": mode,
            "safety": {
                "estop": bool(estop),
                "physicalOutput": bool(physical),
                "driveEnabled": bool(drive_enabled),
                "writable": bool(writable),
                "syncSource": sync_source,
                "feedbackAge": feedback_age,
            },
            "joints": current,
            "targets": targets,
            "velocity": velocity,
            "pose": pose,
            "targetPose": target_pose,
            "speed": round(float(self.speed_override), 1),
            "gripper": {
                "position": gripper_position,
                "target": gripper_target,
                "state": gripper_state,
                "mode": "physical" if physical else "twin",
            },
            "busServos": {
                "pulses": [int(v) for v in self.servo_pulses],
                "available": bool(self.mode == "hardware" and self.protocol == "micropython" and self.link_open),
                "center": 1500,
                "lastTimeMs": int(self.bus_last_time_ms),
                "lastCommandAt": self.bus_last_command_at,
            },
            "program": program,
            "device": device_hint,
            "limits": {
                "joints": [[round(lo, 2), round(hi, 2)] for lo, hi in JOINT_LIMITS],
                "jointNames": list(JOINT_NAMES),
                "jointLabels": list(JOINT_LABELS),
                "maxSpeed": list(MAX_JOINT_SPEED),
            },
            "telemetry": {
                "source": sync_source,
                "loopHz": round(self._loop_hz, 1),
            },
        }

    def bootstrap(self) -> dict:
        cfg = self.settings.get()
        return {
            "state": self.state(),
            "ports": self.ports(),
            "protocols": [dict(v) for v in PROTOCOLS.values()],
            "programs": self.programs.list(),
            "logs": self.logs_since(0, 120),
            "geometry": GEOMETRY.as_dict(),
            "settings": {
                "device": cfg.get("device", {}),
                "motion": {"speedOverride": cfg.get("motion", {}).get("speedOverride", 42)},
            },
        }

    # --------------------------------------------------------------- programs CRUD
    def create_program(self, payload: dict) -> dict:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise RobotError("程序名称不能为空", 422)
        if len(name) > 60:
            raise RobotError("程序名称过长", 422)
        steps = payload.get("steps")
        if not isinstance(steps, list) or not steps:
            raise RobotError("程序至少需要一个步骤", 422)
        clean_steps = []
        for index, raw in enumerate(steps):
            if not isinstance(raw, dict):
                raise RobotError(f"步骤 {index + 1} 格式无效", 422)
            self.validate_joints(raw.get("joints"))
            clean_steps.append(
                {
                    "id": str(raw.get("id") or f"s{uuid4().hex[:8]}"),
                    "name": str(raw.get("name") or f"步骤 {index + 1}")[:40],
                    "joints": _round_list(raw["joints"], 2),
                    "speed": int(_clamp(float(raw.get("speed", 30)), 5, 100)),
                    "dwell": round(_clamp(float(raw.get("dwell", 0.3)), 0, 30), 2),
                    "enabled": bool(raw.get("enabled", True)),
                }
            )
        now = _now_iso()
        program = {
            "id": str(payload.get("id") or f"prog-{uuid4().hex[:8]}"),
            "name": name,
            "description": str(payload.get("description") or "")[:300],
            "sample": False,
            "createdAt": payload.get("createdAt") or now,
            "updatedAt": now,
            "steps": clean_steps,
        }
        saved = self.programs.upsert(program)
        self.log("info", "program", f"程序已保存「{saved['name']}」")
        return saved

    def update_program(self, program_id: str, payload: dict) -> dict:
        existing = self.programs.get(program_id)
        if not existing:
            raise RobotError("程序不存在", 404)
        payload = dict(payload)
        payload["id"] = program_id
        return self.create_program(payload)

    def delete_program(self, program_id: str) -> dict:
        if self.program and self.program.get("id") == program_id and self.program.get("status") == "running":
            raise RobotError("程序正在运行，不能删除", 409)
        if not self.programs.delete(program_id):
            raise RobotError("程序不存在", 404)
        self.log("info", "program", "程序已删除")
        return {"ok": True}
