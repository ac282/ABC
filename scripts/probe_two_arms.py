import time
import serial

for port in ["COM14", "COM15"]:
    print("=== " + port + " ===", flush=True)
    try:
        s = serial.Serial(port, 115200, timeout=0.5, write_timeout=1.0)
    except Exception as exc:
        print("OPEN_FAIL", type(exc).__name__, exc, flush=True)
        continue
    try:
        s.reset_input_buffer()
        for _ in range(3):
            s.write(b"\x03")
            s.flush()
            time.sleep(0.25)
        time.sleep(0.3)
        prompt = s.read(2048)
        print("PROMPT", repr(prompt[-100:]), flush=True)
        code = "import factory.z_main as Z; Z.parse_action('#000P1550T500!'); print('PROBE_OK')\r\n"
        s.write(code.encode())
        s.flush()
        time.sleep(1.0)
        print("REPLY", s.read(4096).decode("utf-8", errors="replace")[-500:], flush=True)
        s.write(b"import factory.z_main as Z; Z.parse_action('#000P1500T500!')\r\n")
        s.flush()
        time.sleep(0.8)
        s.read(2048)
    finally:
        s.close()
