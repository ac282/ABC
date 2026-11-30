"""Small serial smoke test for three arms.

Sends one tiny base move to each arm, returns to center, then sends STOP.
Bypasses the FastAPI service; run only when the service is disconnected.
"""
import time
import serial

PORTS = ["COM11", "COM14", "COM16"]
CENTER = 1500
TEST = 1520
MOVE_MS = 1000


def frame(pulse):
    return f"Z.parse_action('#000P{pulse:04d}T{MOVE_MS:04d}!')"


def open_and_prepare(port):
    handle = serial.Serial(
        port=port,
        baudrate=115200,
        timeout=0.25,
        write_timeout=1.0,
    )
    try:
        handle.dtr = False
        handle.rts = False
    except Exception:
        pass
    # Give the factory main loop time to create Z.uart / Z.servo before
    # interrupting it. Interrupting during boot leaves parse_action without
    # its globals (the earlier NameError).
    time.sleep(3.2)
    handle.reset_input_buffer()
    handle.write(b"\x03\r\n")
    time.sleep(0.35)
    handle.write(b"\x03\r\n")
    time.sleep(0.35)
    handle.write(b"import factory.z_main as Z\r\n")
    time.sleep(0.4)
    handle.write(b"print('THREE_READY', hasattr(Z, 'uart'), hasattr(Z, 'servo'))\r\n")
    time.sleep(0.5)
    reply = handle.read(4096).decode("utf-8", errors="replace").strip()
    print(port, "READY_REPLY", reply[-240:].replace("\r", " ").replace("\n", " | "))
    if "THREE_READY True True" not in reply:
        raise RuntimeError("factory runtime not ready")
    return handle


def send(handle, command, label):
    handle.write((command + "\r\n").encode())
    handle.flush()
    time.sleep(0.25)
    reply = handle.read(4096).decode("utf-8", errors="replace").strip()
    print(handle.port, label, reply[-160:].replace("\r", " ").replace("\n", " | "))


handles = []
try:
    for port in PORTS:
        try:
            handles.append(open_and_prepare(port))
        except Exception as exc:
            print(port, "OPEN_FAIL", type(exc).__name__, exc)

    if len(handles) != len(PORTS):
        print("ABORT: not all ports ready; no motion sent")
    else:
        print("MOVE", TEST, "to all")
        for handle in handles:
            send(handle, frame(TEST), "MOVE_TX")
        time.sleep(1.2)
        print("CENTER", CENTER, "to all")
        for handle in handles:
            send(handle, frame(CENTER), "CENTER_TX")
        time.sleep(1.2)
finally:
    for handle in handles:
        try:
            send(handle, "Z.parse_action('#255PDST!')", "STOP_TX")
        except Exception as exc:
            print(handle.port, "STOP_FAIL", type(exc).__name__, exc)
    for handle in handles:
        try:
            handle.close()
        except Exception:
            pass
    print("DONE")
