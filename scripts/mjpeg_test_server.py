import io
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw

WIDTH, HEIGHT = 640, 360


def frame(index):
    image = Image.new("RGB", (WIDTH, HEIGHT), (22, 28, 22))
    draw = ImageDraw.Draw(image)
    draw.rectangle((80, 80, 560, 280), outline=(239, 106, 61), width=3)
    draw.text((100, 100), "AXIS CAMERA TEST", fill=(230, 230, 220))
    draw.text((100, 130), f"FRAME {index:04d}", fill=(180, 190, 170))
    x = 90 + (index * 8) % 440
    draw.ellipse((x, 200, x + 40, 240), fill=(239, 106, 61))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/stream", "/"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            for index in range(200):
                payload = frame(index)
                self.wfile.write(b"--frame\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(payload)}\r\n\r\n".encode())
                self.wfile.write(payload)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
                time.sleep(0.12)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", 8091), Handler).serve_forever()
