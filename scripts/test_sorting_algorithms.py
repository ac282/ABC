from io import BytesIO
from PIL import Image, ImageDraw
from server.vision import analyze_package, detect_color

BG = (150, 150, 145)
KRAFT = (175, 135, 85)
WHITE = (240, 238, 225)
BLACK = (15, 15, 15)


def package_image(label=True, bars=0, label_box=(160, 100, 500, 320), color=KRAFT):
    image = Image.new("RGB", (640, 480), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle([100, 70, 540, 410], fill=color)
    if label:
        draw.rectangle(label_box, fill=WHITE)
        x0, y0, x1, y1 = label_box
        for index in range(bars):
            x = x0 + 25 + index * 55
            draw.rectangle([x, y0 + 20, x + 18, y1 - 20], fill=BLACK)
    output = BytesIO()
    image.save(output, "JPEG", quality=92)
    return output.getvalue()


def color_image(color, located=True):
    image = Image.new("RGB", (640, 480), BG)
    draw = ImageDraw.Draw(image)
    if located:
        draw.rectangle([230, 170, 410, 330], fill=color)
    output = BytesIO()
    image.save(output, "JPEG", quality=92)
    return output.getvalue()


def check(name, actual, expected):
    ok = all(actual.get(key) == value for key, value in expected.items())
    print(("PASS" if ok else "FAIL"), name, actual)
    return ok


results = []
results.append(check("front-1bar", analyze_package(package_image(True, 1)), {"found": True, "orientation": "front", "bars": 1, "destination": "ganzhou"}))
results.append(check("front-2bar", analyze_package(package_image(True, 2)), {"found": True, "orientation": "front", "bars": 2, "destination": "nanchang"}))
results.append(check("front-3bar", analyze_package(package_image(True, 3)), {"found": True, "orientation": "front", "bars": 3, "destination": "shenzhen"}))
results.append(check("back", analyze_package(package_image(False, 0)), {"found": True, "orientation": "back"}))
results.append(check("misaligned", analyze_package(package_image(True, 1, label_box=(210, 170, 430, 300))), {"found": True, "orientation": "misaligned"}))
results.append(check("no-package", analyze_package(package_image(False, 0, color=BG)), {"found": False}))
results.append(check("white-wall", analyze_package(package_image(False, 0, color=WHITE)), {"found": False}))
results.append(check("red-blob", detect_color(color_image((190, 35, 35)), "red"), {"found": True, "color": "red"}))
results.append(check("green-blob", detect_color(color_image((35, 160, 70)), "green"), {"found": True, "color": "green"}))
results.append(check("blue-blob", detect_color(color_image((35, 80, 200)), "blue"), {"found": True, "color": "blue"}))
results.append(check("yellow-blob", detect_color(color_image((220, 200, 40)), "yellow"), {"found": True, "color": "yellow"}))
print("TOTAL", sum(1 for item in results if item), "/", len(results))
