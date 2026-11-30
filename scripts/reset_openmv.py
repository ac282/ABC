import time
import serial

PORT = "COM19"
print("OPEN", PORT, flush=True)
try:
    ser = serial.Serial(PORT, 115200, timeout=0.3, write_timeout=1.0)
except Exception as exc:
    print("OPEN_FAIL", type(exc).__name__, exc, flush=True)
    raise SystemExit(0)
try:
    ser.reset_input_buffer()
    for _ in range(4):
        ser.write(b"\x03")
        ser.flush()
        time.sleep(0.25)
    time.sleep(0.4)
    reply = ser.read(4096)
    print("REPL_REPLY", reply[-300:], flush=True)
    # If the REPL is available, hard-reset the camera so main.py is reloaded.
    ser.write(b"import machine; machine.reset()\r\n")
    ser.flush()
    time.sleep(1.0)
    print("RESET_SENT", flush=True)
finally:
    try:
        ser.close()
    except Exception:
        pass
