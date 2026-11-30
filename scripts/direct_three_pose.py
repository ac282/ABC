import time
import serial

PORTS = ["COM14", "COM15", "COM16"]
FRAME = "{#000P1500T1000!#001P1278T1000!#002P2019T1000!#003P1856T1000!#004P1500T1000!#005P1360T1000!}"
PY = "import factory.z_main as Z; Z.parse_action('%s'); print('AXIS_DIRECT_OK')" % FRAME

for port in PORTS:
    print("=== " + port + " ===", flush=True)
    try:
        ser = serial.Serial(port, 115200, timeout=0.5, write_timeout=1.0)
    except Exception as exc:
        print("OPEN_FAIL", type(exc).__name__, exc, flush=True)
        continue
    try:
        ser.reset_input_buffer()
        for _ in range(3):
            ser.write(b"\x03")
            ser.flush()
            time.sleep(0.25)
        time.sleep(0.3)
        prompt = ser.read(2048)
        print("PROMPT", repr(prompt[-160:]), flush=True)
        ser.write((PY + "\r\n").encode())
        ser.flush()
        time.sleep(1.6)
        print("REPLY", ser.read(4096).decode("utf-8", errors="replace")[-800:], flush=True)
    except Exception as exc:
        print("RUN_FAIL", type(exc).__name__, exc, flush=True)
    finally:
        try:
            ser.close()
        except Exception:
            pass
