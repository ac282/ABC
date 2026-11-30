import time
import serial

s = serial.Serial("COM19", 115200, timeout=0.5, write_timeout=1.0)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.25)
    time.sleep(0.4)
    print("REPL", s.read(4096)[-600:], flush=True)
    s.write(b"print('ALIVE')\r\n")
    s.flush()
    time.sleep(0.5)
    print("ALIVE", s.read(1024), flush=True)
finally:
    s.close()
