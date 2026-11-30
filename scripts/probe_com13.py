import time
import serial

for port in ("COM13",):
    print("OPEN", port)
    try:
        handle = serial.Serial(port=port, baudrate=115200, timeout=0.2, write_timeout=1.0)
        print("OPENED", handle.is_open)
        try:
            handle.dtr = False
            handle.rts = False
        except Exception as exc:
            print("DTR", type(exc).__name__, exc)
        time.sleep(0.3)
        try:
            handle.write(b"\x03")
            handle.flush()
            print("WROTE_CTRL")
        except Exception as exc:
            print("WRITE_CTRL_FAIL", type(exc).__name__, exc)
        time.sleep(0.3)
        try:
            print("RX_CTRL", handle.read(256))
        except Exception as exc:
            print("READ_CTRL_FAIL", type(exc).__name__, exc)
        try:
            handle.write(b"print('AXIS_PROBE')\r\n")
            handle.flush()
            print("WROTE_PROBE")
        except Exception as exc:
            print("WRITE_PROBE_FAIL", type(exc).__name__, exc)
        time.sleep(0.4)
        try:
            print("RX_PROBE", handle.read(512))
        except Exception as exc:
            print("READ_PROBE_FAIL", type(exc).__name__, exc)
        handle.close()
    except Exception as exc:
        print("OPEN_FAIL", type(exc).__name__, exc)
