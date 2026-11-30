import serial
import time
import base64
from pathlib import Path

PORT = "COM10"
ser = serial.Serial(PORT, 115200, timeout=0.2)
time.sleep(0.4)
try:
    ser.read_all()
    ser.write(b"\x03\x03")
    time.sleep(0.8)
    data = ser.read_all()
    print("RECOVER", repr(data[-800:]))
    ser.write(b"\x01")
    time.sleep(0.15)
    ser.read_all()
    code = (
        "import ubinascii\n"
        "try:\n"
        "    d=open('factory/z_uart.py','rb').read()\n"
        "    print(len(d))\n"
        "    print(ubinascii.b2a_base64(d).decode())\n"
        "except Exception as e:\n"
        "    print('ERR', repr(e))\n"
    )
    ser.write(code.encode() + b"\x04")
    end = time.time() + 8
    out = b""
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            out += chunk
            end = max(end, time.time() + 0.2)
            if b"\x04>" in out:
                break
    print("UART_DUMP_RAW_LEN", len(out))
    text = out.decode("utf-8", "replace")
    print("UART_DUMP_HEAD", repr(text[:200]))
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) >= 2:
        try:
            length = int(lines[0].replace("OK", "").strip())
            b64 = "".join(l for l in lines[1:] if not l.startswith("\x04"))
            raw = base64.b64decode(b64)
            Path("artifacts/device_files/factory_z_uart.py").write_bytes(raw)
            print("UART_FILE_LEN", length, "DECODED", len(raw))
        except Exception as exc:
            print("DECODE_ERROR", exc)
    ser.write(b"\x02")
    time.sleep(0.2)
    print("FINAL", repr(ser.read_all()[-300:]))
finally:
    ser.close()
