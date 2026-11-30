import time
import serial

try:
    s = serial.Serial("COM19", 115200, timeout=0.4, write_timeout=1.0)
except Exception as exc:
    print("OPEN_FAIL", type(exc).__name__, exc, flush=True)
    raise SystemExit(0)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.25)
    time.sleep(0.3)
    print("PROMPT", s.read(2048)[-300:], flush=True)
    s.write(b"import pyb; pyb.bootloader()\r\n")
    s.flush()
    time.sleep(1.2)
    print("BOOT_REPLY", s.read(2048)[-300:], flush=True)
finally:
    s.close()
