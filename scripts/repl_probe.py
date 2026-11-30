import serial
import time

PORT = "COM10"

def drain(ser, duration=1.0):
    end = time.time() + duration
    data = b""
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            data += chunk
            end = max(end, time.time() + 0.12)
    return data

try:
    ser = serial.Serial(PORT, 115200, timeout=0.2)
    time.sleep(2.5)
    boot = drain(ser, 1.0)
    print("BOOT", len(boot), repr(boot[-600:]))
    ser.write(b"\x03")
    print("CTRL_C", repr(drain(ser, 0.8)[:500]))
    ser.write(b"\r\n")
    print("NEWLINE", repr(drain(ser, 0.5)[:500]))
    ser.write(b"print('AXIS_REPL_PING')\r\n")
    print("PING", repr(drain(ser, 1.0)[:800]))
    ser.write(b"\x01")
    print("RAW_MODE", repr(drain(ser, 0.5)[:400]))
    ser.write(b"import os; print(os.listdir())\x04")
    print("LIST", repr(drain(ser, 1.5)[:1200]))
    ser.write(b"\x02")
    print("RAW_EXIT", repr(drain(ser, 0.4)[:400]))
    ser.close()
except Exception as e:
    print("ERROR", type(e).__name__, e)
