import time
import serial

s = serial.Serial("COM14", 115200, timeout=0.6, write_timeout=1.0)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.25)
    time.sleep(0.3)
    s.read(1024)
    commands = [
        "import factory.z_main as Z; print('HAS_UART', hasattr(Z, 'uart'))",
        "import _thread; _thread.start_new_thread(Z.z_main, ()) if not hasattr(Z, 'uart') else None",
        "print('AFTER_BOOT', hasattr(Z, 'uart'))",
        "Z.parse_action('#000P1550T500!'); print('MOVE_OK')",
    ]
    for code in commands:
        print("SEND", code)
        s.write((code + "\r\n").encode())
        s.flush()
        time.sleep(2.5 if "_thread" in code else 1.0)
        print("RECV", repr(s.read(4096)[-600:]))
    s.write(b"Z.parse_action('#000P1500T500!')\r\n")
    s.flush()
    time.sleep(0.8)
finally:
    s.close()
