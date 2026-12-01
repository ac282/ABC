r"""Read JPEG frames from a patched OpenMV camera over USB CDC and serve MJPEG.

The camera's main.py keeps its normal color-detection loop. The host sends one
'b'F'' byte to request a frame; the camera replies with a 4-byte little-endian
JPEG length followed by the JPEG bytes. No camera firmware is overwritten.

Usage:
    .\.venv\Scripts\python.exe -u scripts\openmv_usb_mjpeg.py --port COM19 --http-port 8101
"""
import argparse
import hashlib
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import serial


class FrameReader:
    def __init__(self, port, baudrate=115200, framing="len32", serial_number=None):
        self.port = port
        self.baudrate = baudrate
        # USB serial number of the camera we own; keeps the link on the same
        # physical board when Windows renumbers the COM port.
        self.serial_number = (serial_number or "").strip() or None
        # Two firmwares are in the field: the plain pusher sends a 4-byte
        # little-endian length before each JPEG, the colour-detection firmware
        # sends b"OMV1" + 2-byte little-endian length.  "len32" keeps the old
        # behaviour; "omv1" reads the detector's OMV1 frames.
        self.framing = framing
        self._buffer = None
        self.condition = threading.Condition()
        self.latest = None
        self.frame_id = 0
        self.error = None
        self.stopped = False
        self.serial = None
        self.last_frame_at = time.time()
        self.last_digest = None
        self.last_change_at = time.time()
        self.thread = threading.Thread(target=self._run, name="openmv-reader", daemon=True)

    def _candidate_ports(self):
        """The OpenMV's COM number changes whenever Windows re-enumerates it
        (COM3 -> COM12 -> ...).  When a USB serial number is pinned, only that
        physical camera is accepted; otherwise prefer the configured port and
        then any other port that looks like an OpenMV CDC device."""
        import serial.tools.list_ports as list_ports
        if self.serial_number:
            matches = []
            try:
                for info in list_ports.comports():
                    if (info.serial_number or "").upper() == self.serial_number.upper():
                        matches.append(info.device)
            except Exception:
                pass
            return matches
        found = [self.port]
        try:
            for info in list_ports.comports():
                name = info.device
                desc = (info.description or "") + " " + (info.manufacturer or "")
                hwid = info.hwid or ""
                if name in found:
                    continue
                if ("OpenMV" in desc or "1209" in hwid.upper()
                        or "USB 串行设备" in desc or "USB Serial Device" in desc):
                    found.append(name)
        except Exception:
            pass
        return found

    def _open_any(self, deadline_seconds: float):
        deadline = time.time() + deadline_seconds
        while time.time() < deadline and not self.stopped:
            for name in self._candidate_ports():
                try:
                    ser = serial.Serial(name, self.baudrate, timeout=1.0, write_timeout=1.0)
                    print(f"[OPENMV] opened {name}", flush=True)
                    self.port = name
                    return ser
                except Exception:
                    continue
            time.sleep(0.5)
        return None

    def start(self):
        self.serial = None
        while self.serial is None and not self.stopped:
            self.serial = self._open_any(5.0)
            if self.serial is None:
                print("[OPENMV] no OpenMV port yet, still waiting", flush=True)
                time.sleep(1.0)
        if self.serial is None:
            raise RuntimeError("stopped before the OpenMV appeared")
        time.sleep(0.2)
        self.serial.reset_input_buffer()
        self.last_frame_at = time.time()
        self.thread.start()

    def stop(self):
        self.stopped = True
        if self.serial:
            try:
                self.serial.close()
            except Exception:
                pass

    def _read_exact(self, count):
        data = bytearray()
        deadline = time.time() + 2.0
        while len(data) < count and time.time() < deadline:
            chunk = self.serial.read(count - len(data))
            if chunk:
                data.extend(chunk)
        return bytes(data)

    def _reset_board(self):
        """Hard-reset the board through its REPL.

        Ctrl-D is not enough here: on this board main.py lives on the SD card,
        so the soft reboot prints "MPY: soft reboot" and drops back to the >>>
        prompt without starting the stream again.  Break to the REPL with
        Ctrl-C, then let MicroPython reset the machine.
        """
        if not self.serial:
            return
        try:
            self.serial.write(b"\x03")
            time.sleep(0.4)
            self.serial.reset_input_buffer()
            self.serial.write(b"import machine; machine.reset()\r\n")
            self.serial.flush()
            time.sleep(1.0)
            print("[OPENMV] hard reset sent", flush=True)
        except Exception as exc:
            print(f"[OPENMV] reset write failed: {exc}", flush=True)

    def _recover(self):
        """Hard-reset the board and reopen the CDC port after a stall."""
        print("[OPENMV] frame timeout, recovering", flush=True)
        self._reset_board()
        try:
            if self.serial:
                self.serial.close()
        except Exception:
            pass
        self.serial = None
        # machine.reset() re-enumerates the USB device, so hold the port shut
        # for a moment and then let the usual port scan find it again.
        time.sleep(2.0)
        self._buffer = None
        self.serial = self._open_any(20.0)
        if self.serial is None:
            print("[OPENMV] reopen failed, will retry", flush=True)
            return
        try:
            time.sleep(0.5)
            self.serial.reset_input_buffer()
            self.last_frame_at = time.time()
            self.last_change_at = time.time()
            self.last_digest = None
            print(f"[OPENMV] recovery reopen ok on {self.port}", flush=True)
        except Exception as exc:
            print(f"[OPENMV] recovery failed: {exc}", flush=True)

    def _read_len32(self):
        header = self._read_exact(4)
        if len(header) != 4:
            return None
        size = struct.unpack("<I", header)[0]
        if size < 100 or size > 500000:
            self.serial.reset_input_buffer()
            return None
        jpeg = self._read_exact(size)
        if len(jpeg) != size:
            return None
        if not jpeg.endswith(b"\xff\xd9"):
            jpeg = jpeg + b"\xff\xd9"
        return jpeg

    def _read_omv1(self):
        """Read one b"OMV1" + <u16 length> + JPEG frame, resyncing on the magic."""
        if self._buffer is None:
            self._buffer = bytearray()
        buf = self._buffer
        chunk = self.serial.read(65536)
        if chunk:
            buf.extend(chunk)
        if len(buf) < 6:
            return None
        if bytes(buf[:4]) != b"OMV1":
            index = buf.find(b"OMV1")
            if index < 0:
                del buf[:-3]
                return None
            del buf[:index]
            if len(buf) < 6:
                return None
        size = int.from_bytes(bytes(buf[4:6]), "little")
        if size < 100 or size > 500000:
            del buf[:4]
            return None
        if len(buf) < 6 + size:
            return None
        jpeg = bytes(buf[6:6 + size])
        del buf[:6 + size]
        if not jpeg.startswith(b"\xff\xd8"):
            return None
        if not jpeg.endswith(b"\xff\xd9"):
            jpeg = jpeg + b"\xff\xd9"
        return jpeg

    def _run(self):
        while not self.stopped:
            if time.time() - self.last_change_at > 6.0:
                self._recover()
                if self.stopped:
                    break
            try:
                jpeg = self._read_omv1() if self.framing == "omv1" else self._read_len32()
                if jpeg is None:
                    continue
                digest = hashlib.sha256(jpeg).digest()
                with self.condition:
                    if digest != self.last_digest:
                        self.last_digest = digest
                        self.last_change_at = time.time()
                    self.latest = jpeg
                    self.frame_id += 1
                    self.last_frame_at = time.time()
                    self.error = None
                    self.condition.notify_all()
            except Exception as exc:
                with self.condition:
                    self.error = f"{type(exc).__name__}: {exc}"
                    self.condition.notify_all()
                time.sleep(0.4)

    def wait_frame(self, last_id, timeout=5.0):
        """Newest JPEG; with last_id > -1 wait for a HIGHER frame id.

        The picker passes the id of the frame it measured before moving a
        servo.  Returning the old frame again made the alignment loop correct
        against the pre-move picture -- it looked like the arm "kept moving
        while the box never locked".
        """
        deadline = time.time() + timeout
        with self.condition:
            while True:
                if self.latest is None:
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        return None, last_id
                    self.condition.wait(min(remaining, 0.1))
                    continue
                if time.time() - getattr(self, "last_frame_at", 0.0) > 3.0:
                    return None, last_id
                if last_id is None or last_id < 0 or self.frame_id > last_id:
                    return self.latest, self.frame_id
                remaining = deadline - time.time()
                if remaining <= 0:
                    return self.latest, self.frame_id
                self.condition.wait(min(remaining, 0.1))


class Handler(BaseHTTPRequestHandler):
    reader = None

    def log_message(self, fmt, *args):
        print("[HTTP]", fmt % args, flush=True)

    def _headers(self, content_type, length=None, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/snapshot"):
            # ?since=N  -> wait for a frame NEWER than N before answering.
            # After a servo move the arm must not measure the pre-move image:
            # that lag is what made the alignment loop oscillate.
            since = -1
            try:
                query = self.path.split("?", 1)[1] if "?" in self.path else ""
                for part in query.split("&"):
                    if part.startswith("since="):
                        since = int(part.split("=", 1)[1])
            except Exception:
                since = -1
            frame, frame_id = self.reader.wait_frame(since, timeout=1.0)
            if frame is None:
                self._headers("text/plain; charset=utf-8", 10, 503)
                self.wfile.write("NO FRAME\n".encode())
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(frame)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Frame-Id", str(frame_id))
            self.end_headers()
            self.wfile.write(frame)
            return
        if self.path.startswith("/stream"):
            self._headers("multipart/x-mixed-replace; boundary=frame")
            last_id = -1
            try:
                while True:
                    frame, frame_id = self.reader.wait_frame(last_id, timeout=5.0)
                    if frame is None or frame_id == last_id:
                        time.sleep(0.05)
                        continue
                    last_id = frame_id
                    self.wfile.write(b"--frame\r\n")
                    self.wfile.write(b"Content-Type: image/jpeg\r\n")
                    self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode())
                    self.wfile.write(frame)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        body = (
            "<!doctype html><meta charset='utf-8'><title>OpenMV</title>"
            "<style>body{background:#111;color:#eee;font-family:monospace;text-align:center}"
            "img{max-width:96vw;border:1px solid #444}</style>"
            "<h3>OpenMV USB MJPEG</h3><img src='/stream'>"
            "<p><a style='color:#9cf' href='/snapshot'>snapshot</a></p>"
        ).encode()
        self._headers("text/html; charset=utf-8", len(body))
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM19")
    parser.add_argument("--http-port", type=int, default=8101)
    parser.add_argument("--baudrate", type=int, default=115200)
    parser.add_argument("--framing", choices=("len32", "omv1"), default="len32",
                        help="len32: 4-byte length + JPEG; omv1: OMV1 + u16 length + JPEG")
    parser.add_argument("--serial", default="",
                        help="USB serial number of the camera; follows it across COM renumbering")
    args = parser.parse_args()
    reader = FrameReader(args.port, args.baudrate, framing=args.framing, serial_number=args.serial)
    Handler.reader = reader
    server = ThreadingHTTPServer(("127.0.0.1", args.http_port), Handler)
    # Bind the HTTP port BEFORE a camera is found.  The web page then gets a
    # clean 503 ("NO FRAME") instead of "connection refused", and this process
    # keeps waiting for the camera across an unplug/replug instead of exiting.
    threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
    print(f"OPENMV waiting for camera {args.serial or args.port} -> http://127.0.0.1:{args.http_port}/stream", flush=True)
    try:
        reader.start()
        while not reader.stopped:
            time.sleep(1.0)
    except Exception as exc:
        print(f"[OPENMV] reader stopped: {exc}", flush=True)
    finally:
        reader.stop()
        server.shutdown()


if __name__ == "__main__":
    main()
