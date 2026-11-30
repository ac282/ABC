import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from PIL import Image, ImageDraw

os.environ["AXIS_CAMERA_URL"] = "http://127.0.0.1:8102/snapshot"
from server.sorting import SortingService

CURRENT = {"data": b""}


def make_package(label=True, bars=2):
    image = Image.new("RGB", (640, 480), (150, 150, 145))
    draw = ImageDraw.Draw(image)
    draw.rectangle([100, 70, 540, 410], fill=(175, 135, 85))
    if label:
        draw.rectangle([160, 100, 500, 320], fill=(240, 238, 225))
        for index in range(bars):
            x = 185 + index * 55
            draw.rectangle([x, 120, x + 18, 300], fill=(15, 15, 15))
    out = BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = CURRENT["data"]
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


server = HTTPServer(("127.0.0.1", 8102), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


class FakeController:
    mode = "hardware"
    link_open = True
    drive_enabled = True
    servo_pulses = [1500] * 6

    def __init__(self):
        self.gripper = None
        self.moves = []

    def set_bus_servos(self, items, time_ms=220):
        for item in items:
            self.servo_pulses[item["channel"] - 1] = item["pulse"]
        self.moves.append((items, time_ms))
        return {"ok": True}

    def set_gripper(self, action, value=None):
        self.gripper = action
        return {"ok": True}

    def stop_bus_servos(self):
        return {"ok": True}


POSES = {
    "pick": {"pulses": [1500, 1120, 2290, 1500, 1500, 2500]},
    "inspect": {"pulses": [1400, 1300, 2200, 1500, 1500, 1600]},
    "flip": {"pulses": [1400, 1300, 2200, 1500, 2000, 1600]},
    "bin_ganzhou": {"pulses": [1200, 1300, 2200, 1500, 1500, 1600]},
    "bin_nanchang": {"pulses": [1400, 1300, 2200, 1500, 1500, 1600]},
    "bin_shenzhen": {"pulses": [1600, 1300, 2200, 1500, 1500, 1600]},
    "retreat": {"pulses": [1500, 1500, 1500, 1500, 1500, 1500]},
}


def run_case(name, frame):
    CURRENT["data"] = frame
    fake = FakeController()
    service = SortingService(fake)
    service._sleep = lambda seconds: None
    service._load_poses = lambda: POSES
    service._cycle()
    print(name, service.stats, service._last, "GRIPPER", fake.gripper, "MOVES", len(fake.moves))
    return service.stats


front = run_case("front-2bar", make_package(True, 2))
back = run_case("back", make_package(False, 0))
server.shutdown()
front_ok = front["total"] == 1 and front["front"] == 1 and front["success"] == 1 and front["flipped"] == 0
back_ok = back["total"] == 1 and back["back"] == 1 and back["success"] == 1 and back["flipped"] == 1
print("RESULT", "PASS" if front_ok and back_ok else "FAIL", "front", front_ok, "back", back_ok)
