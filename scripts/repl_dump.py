import serial
import time
import re
import base64
from pathlib import Path

PORT = "COM10"
OUT = Path("artifacts/device_files")
OUT.mkdir(parents=True, exist_ok=True)


def open_ser():
    ser = serial.Serial(PORT, 115200, timeout=0.15)
    time.sleep(0.4)
    ser.write(b"\x03\x03")
    time.sleep(0.3)
    ser.read_all()
    return ser


def raw_exec(ser, code, timeout=6.0):
    ser.write(b"\x01")
    time.sleep(0.1)
    ser.read_all()
    ser.write(code.encode("utf-8") + b"\x04")
    end = time.time() + timeout
    buf = b""
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf += chunk
            end = max(end, time.time() + 0.2)
            if b"\x04>" in buf:
                break
    return buf


def clean_raw(data):
    # Raw REPL response: OK + output +  + exception + >
    try:
        head, rest = data.split(b"OK", 1)
    except ValueError:
        head, rest = b"", data
    parts = rest.split(b"\x04")
    output = parts[0] if parts else b""
    return output.decode("utf-8", "replace")


def dump_file(ser, path):
    code = (
        "import ubinascii\n"
        "try:\n"
        f"    d=open({path!r},'rb').read()\n"
        "    print(len(d))\n"
        "    print(ubinascii.b2a_base64(d).decode())\n"
        "except Exception as e:\n"
        "    print('ERR', repr(e))\n"
    )
    result = clean_raw(raw_exec(ser, code, 12))
    lines = [line.strip() for line in result.splitlines() if line.strip()]
    if not lines:
        print("NO OUTPUT", path)
        return
    try:
        length = int(lines[0])
    except ValueError:
        print("BAD LEN", path, lines[:3])
        return
    b64 = "".join(lines[1:])
    try:
        data = base64.b64decode(b64)
    except Exception as exc:
        print("BASE64 ERROR", path, exc)
        return
    local = OUT / path.replace("/", "_").replace("\\", "_")
    local.write_bytes(data)
    print("DUMP", path, length, "->", local, "b64len", len(b64), "decoded", len(data))


with open_ser() as ser:
    result = clean_raw(raw_exec(ser, "import os\nprint(os.listdir())\nprint(os.listdir('factory'))\n"))
    print("LISTING\n" + result[:2000])
    for path in ["main.py", "boot.py", "factory/z_main.py", "factory/z_servo.py", "factory/z_kinematics.py"]:
        dump_file(ser, path)
    result = clean_raw(raw_exec(ser, "import os\nfor n in os.listdir('factory'): print(repr(n))\n"))
    print("FACTORY LISTING\n" + result[:2000])
