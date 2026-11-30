import time
import serial

try:
    s = serial.Serial("COM17", 115200, timeout=0.5)
except Exception as exc:
    print("OPEN_FAIL", type(exc).__name__, exc, flush=True)
    raise SystemExit(0)
try:
    # Read-only: do not write anything to the device.
    end = time.time() + 4
    chunks = []
    while time.time() < end:
        data = s.read(4096)
        if data:
            chunks.append(data)
    text = b"".join(chunks).decode("utf-8", errors="replace")
    print("LOGLEN", len(text), flush=True)
    print(text[-5000:], flush=True)
finally:
    s.close()
