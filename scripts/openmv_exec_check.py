import struct
import time
import serial

ser = serial.Serial("COM19", 115200, timeout=0.3, write_timeout=1.0)
try:
    ser.reset_input_buffer()
    for _ in range(3):
        ser.write(b"\x03")
        ser.flush()
        time.sleep(0.2)
    time.sleep(0.3)
    ser.reset_input_buffer()
    ser.write(b"exec(open('main.py').read())\r\n")
    ser.flush()
    time.sleep(4.0)
    reply = ser.read(8192)
    print("AFTER_EXEC", reply.decode("utf-8", errors="replace")[-3000:], flush=True)
    ser.write(b"F")
    ser.flush()
    time.sleep(1.0)
    header = ser.read(4)
    print("HEADER", header, flush=True)
    if len(header) == 4:
        size = struct.unpack("<I", header)[0]
        data = ser.read(size)
        print("FRAME", size, len(data), flush=True)
finally:
    ser.close()
