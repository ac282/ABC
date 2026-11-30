import hashlib
import struct
import time
import serial

PORT = "COM19"
for i in range(5):
    try:
        ser = serial.Serial(PORT, 115200, timeout=1.0, write_timeout=1.0)
        time.sleep(0.15)
        ser.reset_input_buffer()
        ser.write(b"F")
        header = ser.read(4)
        if len(header) != 4:
            print(i, "NO_HEADER", header, flush=True)
        else:
            size = struct.unpack("<I", header)[0]
            data = ser.read(size)
            print(i, "SIZE", size, "GOT", len(data), "HASH", hashlib.sha256(data).hexdigest()[:16], flush=True)
        ser.close()
    except Exception as exc:
        print(i, "FAIL", type(exc).__name__, exc, flush=True)
    time.sleep(0.2)
