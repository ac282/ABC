"""Threaded serial transport used by the control service.

Only bytes explicitly requested by the operator leave this process. The
transport itself never transmits a handshake, probe, or motion command.
"""
from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Callable

import serial
from serial.tools import list_ports


LogFn = Callable[[str, str, str], None]
LineFn = Callable[[str], None]


@dataclass
class PortDescription:
    device: str
    description: str
    hwid: str
    manufacturer: str | None = None
    product: str | None = None
    serial_number: str | None = None
    vid: int | None = None
    pid: int | None = None

    def as_dict(self) -> dict:
        return {
            "device": self.device,
            "description": self.description or "串行设备",
            "hwid": self.hwid,
            "manufacturer": self.manufacturer,
            "product": self.product,
            "serialNumber": self.serial_number,
            "vid": self.vid,
            "pid": self.pid,
        }


def list_serial_ports() -> list[dict]:
    ports: list[PortDescription] = []
    for info in list_ports.comports():
        ports.append(
            PortDescription(
                device=info.device,
                description=info.description or "",
                hwid=info.hwid or "",
                manufacturer=info.manufacturer,
                product=getattr(info, "product", None),
                serial_number=info.serial_number,
                vid=info.vid,
                pid=info.pid,
            )
        )
    ports.sort(key=lambda p: p.device)
    return [p.as_dict() for p in ports]


class SerialLink:
    def __init__(self, on_log: LogFn, on_line: LineFn):
        self._on_log = on_log
        self._on_line = on_line
        self._serial: serial.Serial | None = None
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._write_lock = threading.Lock()
        self._serial_lock = threading.RLock()
        self.port: str | None = None
        self.baudrate = 115200
        self.bytes_rx = 0
        self.bytes_tx = 0
        self.last_rx_at: float | None = None
        self.last_tx_at: float | None = None
        self.connected_at: float | None = None
        self.last_error: str | None = None
        self.failed = False
        self._rx_window_start = time.time()
        self._rx_log_count = 0
        self._rx_suppressed = 0

    @property
    def is_open(self) -> bool:
        with self._serial_lock:
            return bool(self._serial and self._serial.is_open and not self.failed)

    def open(self, port: str, baudrate: int = 115200) -> dict:
        self.close()
        try:
            handle = serial.Serial(
                port=port,
                baudrate=int(baudrate),
                timeout=0.12,
                write_timeout=0.8,
            )
            # Deassert flow control lines where the platform allows it.
            try:
                handle.dtr = False
                handle.rts = False
            except (OSError, serial.SerialException):
                pass
            handle.reset_input_buffer()
            with self._serial_lock:
                self._serial = handle
            self.port = port
            self.baudrate = int(baudrate)
            self.bytes_rx = 0
            self.bytes_tx = 0
            self.last_error = None
            self.failed = False
            self.connected_at = time.time()
            self._stop.clear()
            self._reader = threading.Thread(target=self._reader_loop, name="serial-reader", daemon=True)
            self._reader.start()
            self._on_log("ok", "serial", f"串口 {port} 已打开 · {baudrate} baud · 只接收，不自动发送")
            return {"ok": True}
        except Exception as exc:  # pyserial raises platform-specific subclasses
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._on_log("error", "serial", f"无法打开 {port}：{self.last_error}")
            return {"ok": False, "error": self.last_error}

    def close(self) -> None:
        self._stop.set()
        with self._serial_lock:
            handle = self._serial
            self._serial = None
        if handle is not None:
            try:
                if handle.is_open:
                    handle.close()
            except Exception:
                pass
        reader = self._reader
        if reader and reader.is_alive() and reader is not threading.current_thread():
            reader.join(timeout=0.7)
        self._reader = None
        self.port = None
        self.failed = False

    def reconnect(self, port: str | None = None, baudrate: int | None = None) -> dict:
        if not port and not self.port:
            return {"ok": False, "error": "没有可重连的串口"}
        return self.open(port or self.port or "", baudrate or self.baudrate)

    def send_control(self, data: bytes, label: str = "") -> dict:
        """Send terminal control bytes for REPL takeover (not a command line)."""
        with self._write_lock:
            with self._serial_lock:
                handle = self._serial
            if handle is None or not handle.is_open:
                return {"ok": False, "error": "串口未连接"}
            try:
                handle.write(data)
                handle.flush()
                self.bytes_tx += len(data)
                self.last_tx_at = time.time()
                if label:
                    self._on_log("tx", "repl", label)
                return {"ok": True, "bytes": len(data)}
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._on_log("error", "serial", f"控制字节写入失败：{self.last_error}")
                return {"ok": False, "error": self.last_error}

    def send(self, text: str, *, line_ending: str = "\n", raw: bool = False) -> dict:
        payload = text.encode("utf-8", errors="replace") if raw else (text + line_ending).encode("utf-8")
        with self._write_lock:
            with self._serial_lock:
                handle = self._serial
            if handle is None or not handle.is_open:
                return {"ok": False, "error": "串口未连接"}
            try:
                handle.write(payload)
                handle.flush()
                self.bytes_tx += len(payload)
                self.last_tx_at = time.time()
                display = text if raw else text.replace("\n", " ")
                self._on_log("tx", "serial", display)
                return {"ok": True, "bytes": len(payload)}
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._on_log("error", "serial", f"写入失败：{self.last_error}")
                return {"ok": False, "error": self.last_error}

    def status(self) -> dict:
        age = None
        if self.last_rx_at:
            age = round(time.time() - self.last_rx_at, 2)
        return {
            "isOpen": self.is_open,
            "port": self.port,
            "baudrate": self.baudrate,
            "bytesRx": self.bytes_rx,
            "bytesTx": self.bytes_tx,
            "lastRxAge": age,
            "lastError": self.last_error,
            "connectedAt": self.connected_at,
            "failed": self.failed,
        }

    def _reader_loop(self) -> None:
        buffer = b""
        last_data = time.time()
        while not self._stop.is_set():
            with self._serial_lock:
                handle = self._serial
            if handle is None:
                break
            try:
                waiting = handle.in_waiting
                chunk = handle.read(max(1, min(waiting, 512)))
            except Exception as exc:
                if self._stop.is_set():
                    break
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.failed = True
                self._on_log("error", "serial", f"串口读取中断：{self.last_error}")
                break
            if chunk:
                buffer += chunk
                self.bytes_rx += len(chunk)
                self.last_rx_at = time.time()
                last_data = time.time()
                while b"\n" in buffer or b"\r" in buffer:
                    separators = [i for i in (buffer.find(b"\n"), buffer.find(b"\r")) if i >= 0]
                    split_at = min(separators)
                    line, buffer = buffer[:split_at], buffer[split_at + 1:]
                    self._emit(line)
                # A binary device may never send line endings; surface bursts as hex.
                if len(buffer) > 2 and time.time() - last_data > 0.35 and handle.in_waiting == 0:
                    self._emit_binary(buffer)
                    buffer = b""
            else:
                if buffer and time.time() - last_data > 0.25:
                    self._emit(buffer)
                    buffer = b""
                time.sleep(0.015)
        if buffer:
            self._emit(buffer)

    def _log_rx(self, text: str) -> None:
        """Bound UI/log growth when a firmware emits high-rate debug frames."""
        now = time.time()
        if now - self._rx_window_start >= 1.0:
            if self._rx_suppressed:
                self._on_log("info", "serial", f"串口高频数据已折叠 {self._rx_suppressed} 条")
            self._rx_window_start = now
            self._rx_log_count = 0
            self._rx_suppressed = 0
        if self._rx_log_count < 8:
            self._on_log("rx", "serial", text)
        else:
            self._rx_suppressed += 1
        self._rx_log_count += 1

    def _emit(self, data: bytes) -> None:
        clean = data.replace(b"\x00", b"")
        if not clean:
            return
        try:
            text = clean.decode("utf-8")
        except UnicodeDecodeError:
            self._emit_binary(clean)
            return
        text = text.strip()
        if text:
            self._log_rx(text)
            self._on_line(text)

    def _emit_binary(self, data: bytes) -> None:
        text = " ".join(f"{b:02X}" for b in data[:96])
        if len(data) > 96:
            text += " …"
        self._log_rx(f"[HEX] {text}")


class MirroredSerial:
    """Write the same bytes to a primary and an optional second arm.

    The primary link supplies all state and logs. The mirror executes the same
    operator commands; its replies are intentionally discarded so the two
    ESP32 REPLs cannot drive the application state independently.
    """

    def __init__(self, primary: SerialLink, mirror: SerialLink):
        self.primary = primary
        self.mirror = mirror
        self.mirror_port: str | None = None
        self.mirror_error: str | None = None

    @property
    def is_open(self) -> bool:
        return self.primary.is_open

    @property
    def port(self) -> str | None:
        return self.primary.port

    @property
    def baudrate(self) -> int:
        return self.primary.baudrate

    def open(self, port: str, baudrate: int = 115200, mirror_port: str | None = None) -> dict:
        self.mirror_port = str(mirror_port).strip() if mirror_port else None
        if self.mirror_port and self.mirror_port.lower() == str(port).strip().lower():
            self.mirror_port = None
        self.mirror_error = None
        self.mirror.close()
        result = self.primary.open(port, baudrate)
        if not result.get("ok"):
            return result
        if self.mirror_port:
            mirror_result = self.mirror.open(self.mirror_port, baudrate)
            if not mirror_result.get("ok"):
                self.mirror_error = str(mirror_result.get("error") or "副机串口打开失败")
                self.primary._on_log(
                    "warn", "serial", f"副机 {self.mirror_port} 未连接：{self.mirror_error}；主机继续"
                )
                self.mirror.close()
            else:
                self.primary._on_log("ok", "serial", f"双机同步已建立 · 副机 {self.mirror_port}")
        return result

    def close(self) -> None:
        self.mirror.close()
        self.primary.close()
        self.mirror_port = None
        self.mirror_error = None

    def reconnect(self, port: str | None = None, baudrate: int | None = None) -> dict:
        return self.open(port or self.primary.port or "", baudrate or self.primary.baudrate, self.mirror_port)

    def send_control(self, data: bytes, label: str = "") -> dict:
        result = self.primary.send_control(data, label)
        if result.get("ok") and self.mirror.is_open:
            self._mirror_call("send_control", data, label)
        return result

    def send(self, text: str, *, line_ending: str = "\n", raw: bool = False) -> dict:
        result = self.primary.send(text, line_ending=line_ending, raw=raw)
        if result.get("ok") and self.mirror.is_open:
            self._mirror_call("send", text, line_ending=line_ending, raw=raw)
        return result

    def _mirror_call(self, method: str, *args, **kwargs) -> None:
        try:
            result = getattr(self.mirror, method)(*args, **kwargs)
        except Exception as exc:
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if not result.get("ok"):
            self.mirror_error = str(result.get("error") or "副机写入失败")
            self.primary._on_log(
                "warn", "serial", f"副机 {self.mirror_port} 写入失败：{self.mirror_error}；主机继续"
            )
            self.mirror.close()
        else:
            self.mirror_error = None

    def status(self) -> dict:
        status = self.primary.status()
        status["mirror"] = {
            "enabled": bool(self.mirror_port),
            "port": self.mirror_port,
            "isOpen": self.mirror.is_open,
            "bytesTx": self.mirror.bytes_tx,
            "lastError": self.mirror_error or self.mirror.last_error,
        }
        return status


class MultiMirroredSerial:
    """Fan the same commands out to one primary and several mirrored arms."""

    def __init__(self, primary: SerialLink, mirrors: list[SerialLink]):
        self.primary = primary
        self.mirrors = list(mirrors)
        self.mirror_ports: list[str] = []
        self.mirror_errors: dict[str, str] = {}

    @property
    def is_open(self) -> bool:
        return self.primary.is_open

    @property
    def port(self) -> str | None:
        return self.primary.port

    @property
    def baudrate(self) -> int:
        return self.primary.baudrate

    def open(
        self,
        port: str,
        baudrate: int = 115200,
        mirror_ports: list[str] | None = None,
    ) -> dict:
        requested = []
        for candidate in mirror_ports or []:
            value = str(candidate).strip()
            if not value or value.lower() == str(port).strip().lower():
                continue
            if value not in requested:
                requested.append(value)
        if len(requested) > len(self.mirrors):
            self.primary._on_log(
                "warn", "serial", f"最多支持 {len(self.mirrors)} 台副机，多余的端口已忽略"
            )
        self.mirror_ports = requested[: len(self.mirrors)]
        self.mirror_errors = {}
        for mirror in self.mirrors:
            mirror.close()
        result = self.primary.open(port, baudrate)
        if not result.get("ok"):
            self.mirror_ports = []
            return result
        opened = 0
        for mirror_port, mirror in zip(self.mirror_ports, self.mirrors):
            mirror_result = mirror.open(mirror_port, baudrate)
            if mirror_result.get("ok"):
                opened += 1
            else:
                self.mirror_errors[mirror_port] = str(
                    mirror_result.get("error") or "副机串口打开失败"
                )
                self.primary._on_log(
                    "warn", "serial", f"副机 {mirror_port} 未连接：{self.mirror_errors[mirror_port]}"
                )
                mirror.close()
        if self.mirror_ports:
            self.primary._on_log(
                "ok", "serial", f"多机同步已建立 · {opened}/{len(self.mirror_ports)} 台副机"
            )
        return result

    def close(self) -> None:
        for mirror in self.mirrors:
            mirror.close()
        self.primary.close()
        self.mirror_ports = []
        self.mirror_errors = {}

    def reconnect(self, port: str | None = None, baudrate: int | None = None) -> dict:
        return self.open(
            port or self.primary.port or "",
            baudrate or self.primary.baudrate,
            list(self.mirror_ports),
        )

    def send_control(self, data: bytes, label: str = "") -> dict:
        result = self.primary.send_control(data, label)
        if result.get("ok"):
            for index, mirror in enumerate(self.mirrors):
                if index < len(self.mirror_ports) and mirror.is_open:
                    self._mirror_call(index, "send_control", data, label)
        return result

    def send(self, text: str, *, line_ending: str = "\n", raw: bool = False) -> dict:
        result = self.primary.send(text, line_ending=line_ending, raw=raw)
        if result.get("ok"):
            for index, mirror in enumerate(self.mirrors):
                if index < len(self.mirror_ports) and mirror.is_open:
                    self._mirror_call(index, "send", text, line_ending=line_ending, raw=raw)
        return result

    def prepare_mirrors(self, on_log=None) -> None:
        """Make sure every mirror is sitting at a MicroPython REPL prompt."""
        for index, port in enumerate(self.mirror_ports):
            mirror = self.mirrors[index]
            if not mirror.is_open:
                continue
            before = mirror.bytes_rx
            for _ in range(3):
                mirror.send_control(b"\x03", "mirror REPL Ctrl-C")
                time.sleep(0.2)
            mirror.send_control(b"\x02", "mirror REPL Ctrl-B")
            time.sleep(0.1)
            mirror.send_control(b"\r\n", "mirror REPL ENTER")
            time.sleep(0.25)
            mirror.send("print('AXIS_MIRROR_READY')", line_ending="\r\n")
            time.sleep(0.5)
            if mirror.bytes_rx > before:
                if on_log:
                    on_log("ok", "repl", f"副机 {port} REPL 已响应")
            else:
                if on_log:
                    on_log("warn", "repl", f"副机 {port} REPL 无回显，后续命令可能不执行")

    def _mirror_call(self, index: int, method: str, *args, **kwargs) -> None:
        mirror = self.mirrors[index]
        mirror_port = self.mirror_ports[index]
        try:
            result = getattr(mirror, method)(*args, **kwargs)
        except Exception as exc:
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if not result.get("ok"):
            self.mirror_errors[mirror_port] = str(result.get("error") or "副机写入失败")
            self.primary._on_log(
                "warn", "serial", f"副机 {mirror_port} 写入失败：{self.mirror_errors[mirror_port]}"
            )
            mirror.close()
        else:
            self.mirror_errors.pop(mirror_port, None)

    def status(self) -> dict:
        status = self.primary.status()
        entries = []
        for index, port in enumerate(self.mirror_ports):
            mirror = self.mirrors[index]
            entries.append(
                {
                    "enabled": True,
                    "port": port,
                    "isOpen": mirror.is_open,
                    "bytesTx": mirror.bytes_tx,
                    "bytesRx": mirror.bytes_rx,
                    "lastError": self.mirror_errors.get(port) or mirror.last_error,
                }
            )
        status["mirrors"] = entries
        status["mirror"] = entries[0] if entries else {
            "enabled": False,
            "port": None,
            "isOpen": False,
            "bytesTx": 0,
            "bytesRx": 0,
            "lastError": None,
        }
        return status
