import time
import serial

s = serial.Serial("COM19", 115200, timeout=0.5, write_timeout=1.0)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.2)
    time.sleep(0.3)
    s.read(2048)
    s.write(b"import pyb; help(pyb.bootloader)\r\n")
    s.flush()
    time.sleep(1.0)
    print(s.read(4096).decode("utf-8", errors="replace"))
finally:
    s.close()
