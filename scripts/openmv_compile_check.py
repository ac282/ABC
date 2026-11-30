import time
import serial

PORT = "COM19"
ser = serial.Serial(PORT, 115200, timeout=0.3, write_timeout=1.0)
try:
    ser.reset_input_buffer()
    for _ in range(3):
        ser.write(b"\x03")
        ser.flush()
        time.sleep(0.25)
    time.sleep(0.3)
    print("PROMPT", ser.read(2048)[-200:], flush=True)
    code = "f=open('main.py'); compile(f.read(),'main.py','exec'); f.close(); print('COMPILE_OK')\r\n"
    ser.write(code.encode())
    ser.flush()
    time.sleep(1.0)
    print("RESULT", ser.read(8192).decode("utf-8", errors="replace"), flush=True)
finally:
    ser.close()
