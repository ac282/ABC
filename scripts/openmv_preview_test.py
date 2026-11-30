import time
from openmv import Camera
from PIL import Image

port = "COM19"
print("CONNECT", port, flush=True)
cam = Camera(port)
try:
    cam.connect()
    print("SYSINFO", cam.sysinfo, flush=True)
    print("VERINFO", cam.verinfo, flush=True)
    status = cam.read_status()
    print("STATUS", status, flush=True)
    cam.streaming(True)
    deadline = time.time() + 5
    got = None
    while time.time() < deadline:
        frame = cam.read_frame()
        if frame:
            got = frame
            break
        time.sleep(0.2)
    if got:
        print("FRAME", got["width"], got["height"], got["format"], got["depth"], got["raw_size"], flush=True)
        Image.frombytes("RGB", (got["width"], got["height"]), got["data"]).save("artifacts/openmv-preview.png")
        print("SAVED artifacts/openmv-preview.png", flush=True)
    else:
        print("NO_FRAME", flush=True)
    cam.streaming(False)
finally:
    try:
        cam.disconnect()
    except Exception:
        pass
print("DONE", flush=True)
