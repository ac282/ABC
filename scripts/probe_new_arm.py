import time
import serial

s = serial.Serial("COM14", 115200, timeout=0.6, write_timeout=1.0)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.25)
    time.sleep(0.4)
    print("PROMPT", repr(s.read(2048)[-200:]))
    for code in [
        "print('PING')",
        "import os; print('UNAME', os.uname())",
        "import factory.z_main as Z; print('FACTORY_OK')",
        "Z.parse_action('#000P1550T500!'); print('MOVE_OK')",
    ]:
        print("SEND", code)
        s.write((code + "\r\n").encode())
        s.flush()
        time.sleep(1.2)
        print("RECV", repr(s.read(4096)[-500:]))
    s.write(b"import factory.z_main as Z; Z.parse_action('#000P1500T500!')\r\n")
    s.flush()
    time.sleep(0.8)
    s.read(2048)
finally:
    s.close()
