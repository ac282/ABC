import time
import serial

PORT = "COM17"
print("OPEN", PORT)
try:
    handle = serial.Serial(PORT, 115200, timeout=0.2)
except Exception as exc:
    print("OPEN_FAIL", type(exc).__name__, exc)
    raise SystemExit(0)
try:
    handle.dtr = False
    handle.rts = False
except Exception:
    pass
end = time.time() + 6
raw = b""
while time.time() < end:
    try:
        chunk = handle.read(512)
    except Exception as exc:
        print("READ_FAIL", type(exc).__name__, exc)
        break
    if chunk:
        raw += chunk
print("BYTES", len(raw))
print(raw.decode("utf-8", errors="replace")[-8000:])
handle.close()
