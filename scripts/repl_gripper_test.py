import serial
import time

PORT = "COM10"


def open_repl():
    ser = serial.Serial(PORT, 115200, timeout=0.2)
    time.sleep(1.5)
    ser.read_all()
    ser.write(b"\x03\x03")
    time.sleep(0.5)
    read_all(ser, 0.3)
    return ser


def read_all(ser, duration=0.8):
    end = time.time() + duration
    data = b""
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            data += chunk
            end = max(end, time.time() + 0.15)
    return data


def raw_exec(ser, code, wait=1.2):
    ser.write(b"\x01")
    time.sleep(0.1)
    read_all(ser, 0.1)
    ser.write(code.encode("utf-8") + b"\x04")
    time.sleep(wait)
    return read_all(ser, 0.8)


def main():
    ser = open_repl()
    try:
        info = raw_exec(ser, "import factory.z_main as Z\nprint('HAS', hasattr(Z,'servo'))\nprint('CUR', Z.servo.servo_dict['cur'] if hasattr(Z,'servo') else None)\n")
        print("INFO", repr(info[:2000]))
        original = None
        # Try to read current gripper position from the same object.
        code = (
            "import factory.z_main as Z\n"
            "orig=Z.servo.servo_dict['cur'][5]\n"
            "print('ORIG', orig)\n"
            "Z.servo.servo_set(5,1200,800)\n"
        )
        result = raw_exec(ser, code, 0.3)
        print("SET", repr(result[:1500]))
        time.sleep(1.2)
        check = raw_exec(ser, "import factory.z_main as Z\nprint('CUR5', Z.servo.servo_dict['cur'][5], 'AIM5', Z.servo.servo_dict['aim'][5])\n", 0.8)
        print("CHECK", repr(check[:1500]))
        # Write a small bridge stub marker for later host control, but don't move further.
        ser.write(b"\x02")
        time.sleep(0.2)
        read_all(ser, 0.3)
    finally:
        ser.close()


main()
