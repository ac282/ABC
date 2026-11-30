import hashlib
import struct
import time
import serial

ser = serial.Serial("COM19", 115200, timeout=0.5, write_timeout=1.0)
count = 0
end = time.time() + 6
try:
    while time.time() < end:
        header = ser.read(4)
        if len(header) != 4:
            print("NO_HEADER", repr(header), flush=True)
            continue
        size = struct.unpack("<I", header)[0]
        if size <= 0 or size > 500000:
            print("BAD_SIZE", size, flush=True)
            continue
        data = ser.read(size)
        count += 1
        print("FRAME", count, size, len(data), hashlib.sha256(data).hexdigest()[:12], flush=True)
finally:
    ser.close()
print("TOTAL", count, flush=True)
