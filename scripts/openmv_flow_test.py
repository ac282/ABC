import hashlib
import struct
import time
import serial

s = serial.Serial("COM19", 115200, timeout=0.5, write_timeout=1.0, rtscts=True, dsrdtr=True)
try:
    s.reset_input_buffer()
    for _ in range(3):
        s.write(b"\x03")
        s.flush()
        time.sleep(0.2)
    time.sleep(0.3)
    s.read(1024)
    s.write(b"exec(open('main.py').read())\r\n")
    s.flush()
    print("EXEC_SENT", flush=True)
    end = time.time() + 12
    count = 0
    while time.time() < end:
        header = s.read(4)
        if len(header) != 4:
            continue
        size = struct.unpack("<I", header)[0]
        if size <= 0 or size > 500000:
            print("BAD", size, flush=True)
            continue
        data = s.read(size)
        count += 1
        print("FRAME", count, size, len(data), hashlib.sha256(data).hexdigest()[:12], flush=True)
finally:
    s.close()
print("TOTAL", count, flush=True)
