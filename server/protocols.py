"""Serial command encoders.

The protocol name is intentionally separate from the transport. Selecting a
protocol in the UI is the operator's assertion about the connected firmware;
the backend still requires an explicit enable before a motion line is sent.
"""
from __future__ import annotations

import json
from typing import Any


PROTOCOLS: dict[str, dict[str, Any]] = {
    "monitor": {
        "id": "monitor",
        "label": "只读监听",
        "description": "打开串口并记录回传，不发送任何字节。",
        "writable": False,
    },
    "json": {
        "id": "json",
        "label": "AXIS JSON Lines",
        "description": "每行一条 JSON。适合 AXIS A6 固件或自行实现的桥接器，支持轴与夹爪。",
        "writable": True,
    },
    "custom": {
        "id": "custom",
        "label": "自定义 ASCII",
        "description": "使用 data/settings.json 中的命令模板；支持轴与夹爪占位符。",
        "writable": True,
    },
    "micropython": {
        "id": "micropython",
        "label": "MicroPython REPL · 实机总线",
        "description": "接管 ESP32 的 MicroPython REPL，通过固件 parse_action 向 UART2 总线/PWM 发送 S1–S6 脉宽帧。原固件动作循环会暂停。",
        "writable": True,
    },
}


PLACEHOLDERS = (
    "j1", "j2", "j3", "j4", "j5", "j6",
    "x", "y", "z", "rx", "ry", "rz", "speed", "seq",
    "value", "action", "pulse",
)


def protocol_public_list() -> list[dict]:
    return [dict(v) for v in PROTOCOLS.values()]


def encode_json(kind: str, payload: dict) -> str:
    body = {"v": 1, "seq": payload.get("seq", 0), "type": kind}
    if kind == "move":
        body["joints"] = [round(float(v), 3) for v in payload.get("joints", [])]
        body["speed"] = int(round(payload.get("speed", 30)))
        body["pose"] = {k: round(float(v), 3) for k, v in payload.get("pose", {}).items()}
    elif kind == "enable":
        body["state"] = True
    elif kind == "disable":
        body["state"] = False
    elif kind == "stop":
        body["reason"] = payload.get("reason", "operator")
    elif kind == "home":
        body["speed"] = int(round(payload.get("speed", 20)))
    elif kind == "gripper":
        body["value"] = round(float(payload.get("value", 0)), 1)
        body["action"] = str(payload.get("action", "set"))
        body["speed"] = int(round(payload.get("speed", 30)))
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def encode_custom(kind: str, templates: dict, payload: dict) -> str:
    template = str(templates.get(kind) or "").strip()
    if not template:
        raise ValueError(f"自定义协议缺少 {kind} 命令模板")
    values: dict[str, Any] = {
        "speed": int(round(payload.get("speed", 30))),
        "seq": payload.get("seq", 0),
        "value": round(float(payload.get("value", 0)), 1),
        "action": str(payload.get("action", "set")),
        "pulse": int(round(500 + (max(0.0, min(100.0, float(payload.get("value", 0)))) / 100.0) * 2000)),
    }
    for index, value in enumerate(payload.get("joints", []), start=1):
        values[f"j{index}"] = round(float(value), 2)
    for key, value in (payload.get("pose") or {}).items():
        values[key] = round(float(value), 2)
    for placeholder in PLACEHOLDERS:
        values.setdefault(placeholder, 0)
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"自定义模板格式化失败：{exc}") from exc


def encode_micropython(kind: str, payload: dict) -> str:
    """Commands executed inside the existing factory MicroPython runtime.

    The servo model in factory/z_servo.py keeps running its 20 ms timer even
    after the main action loop is interrupted. Gripper channel = ID 5;
    1200 us is open and 1700 us is closed per the vendor firmware.
    """
    if kind == "gripper":
        action = str(payload.get("action", "set"))
        if action == "open":
            pulse = 1200
        elif action == "close":
            pulse = 1700
        else:
            value = max(0.0, min(100.0, float(payload.get("value", 50))))
            pulse = int(round(1700 - value * 5))
        frame = f"#005P{pulse}T0800!"
        return (
            "import factory.z_main as Z; "
            f"Z.parse_action('{frame}'); "
            f"print('AXIS_BUS_GRIP',{pulse})"
        )
    if kind == "stop":
        return "import factory.z_main as Z; Z.parse_action('#255PDST!'); print('AXIS_STOP')"
    if kind == "disable":
        return "import factory.z_main as Z; Z.parse_action('#255PDST!'); print('AXIS_DISABLE')"
    if kind == "enable":
        return "print('AXIS_REPL_READY')"
    if kind == "servo":
        channel = int(payload.get("channel", 1))
        pulse = int(payload.get("pulse", 1500))
        time_ms = int(payload.get("timeMs", 600))
        if channel < 1 or channel > 6:
            raise ValueError("总线舵机通道必须为 1–6")
        if pulse < 500 or pulse > 2500:
            raise ValueError("总线脉宽必须在 500–2500 µs")
        index = channel - 1
        frame = f"#{index:03d}P{pulse:04d}T{time_ms:04d}!"
        return (
            "import factory.z_main as Z; "
            f"Z.parse_action('{frame}'); "
            f"print('AXIS_SERVO',{index},{pulse})"
        )
    if kind == "servos":
        items = payload.get("servos", [])
        time_ms = int(payload.get("timeMs", 220))
        if not items:
            raise ValueError("多轴指令至少需要一个通道")
        if time_ms < 80 or time_ms > 5000:
            raise ValueError("多轴动作时间必须在 80–5000 ms")
        frames = []
        for item in items:
            channel = int(item.get("channel", 0))
            pulse = int(item.get("pulse", 0))
            if channel < 1 or channel > 6:
                raise ValueError("总线舵机通道必须为 1–6")
            if pulse < 500 or pulse > 2500:
                raise ValueError("总线脉宽必须在 500–2500 µs")
            frames.append(f"#{channel - 1:03d}P{pulse:04d}T{time_ms:04d}!")
        group = "{" + "".join(frames) + "}"
        return (
            "import factory.z_main as Z; "
            f"Z.parse_action('{group}'); "
            f"print('AXIS_SERVOS',{len(frames)})"
        )
    raise ValueError("该动作不受 REPL 总线模式支持")


def encode_command(protocol: str, kind: str, payload: dict, custom_templates: dict | None = None) -> str:
    if protocol == "json":
        return encode_json(kind, payload)
    if protocol == "custom":
        return encode_custom(kind, custom_templates or {}, payload)
    if protocol == "micropython":
        return encode_micropython(kind, payload)
    raise ValueError("只读协议不会生成命令")


def parse_feedback(line: str) -> dict | None:
    text = line.strip()
    if not text.startswith("{"):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None
