import serial
import time

PORT = "COM10"
ser = serial.Serial(PORT, 115200, timeout=0.2)
time.sleep(1.0)
ser.read_all()
ser.write(b"\x03\x03")
time.sleep(0.6)
print("PROMPT", repr(ser.read_all()[-300:]))

def send(code, wait=1.5):
    ser.write(code.encode() + b"\r")
    time.sleep(wait)
    data = ser.read_all()
    print("RESP", repr(data[-1200:]))
    return data

send("import factory.z_main as Z; Z.parse_action('#005P1700T1200!'); print('AXIS_BUS_GRIP 1700')", 1.5)
time.sleep(0.8)
send("import factory.z_main as Z; Z.parse_action('#005P1200T1200!'); print('AXIS_BUS_GRIP 1200')", 1.5)
time.sleep(0.5)
ser.close()
