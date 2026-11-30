from pathlib import Path

src = Path(r"D:\机械臂操控系统\artifacts\openmv-main-backup.py")
dst = Path(r"D:\机械臂操控系统\artifacts\openmv-main-snapshot.py")
text = src.read_text(encoding="utf-8")
print("ORIGINAL", len(text))
text = text.replace("from pyb import UART", "from pyb import UART, USB_VCP", 1)
text = text.replace("import utime", "import utime\nimport struct", 1)
text = text.replace(
    "    global sensor, clock, uart3            # 设置为全局变量",
    "    global sensor, clock, uart3, usb       # 设置为全局变量",
    1,
)
text = text.replace(
    "    uart3 = UART(3, 115200)                # 初始化串口3，设置波特率为115200",
    "    uart3 = UART(3, 115200)                # 初始化串口3，设置波特率为115200\n    usb = USB_VCP()                        # USB CDC frame channel",
    1,
)
needle = "        img = sensor.snapshot()            # 拍一张照片并返回图像"
addition = """
        # === AXIS camera stream: one JPEG per host F request ===
        if usb.any():
            try:
                if usb.read(1) == b'F':
                    jpg = img.compress(quality=30)
                    data = jpg.bytearray()
                    usb.send(struct.pack('<I', len(data)))
                    usb.send(data)
            except Exception:
                pass
"""
if needle not in text:
    raise SystemExit("SNAPSHOT_LINE_NOT_FOUND")
text = text.replace(needle, needle + addition, 1)
dst.write_text(text, encoding="utf-8")
print("PATCHED", len(text), dst)
