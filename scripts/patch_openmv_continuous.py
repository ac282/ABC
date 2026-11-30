from pathlib import Path

path = Path(r"F:\main.py")
text = path.read_text(encoding="utf-8")
old = (
    "        if usb.any():\n"
    "            try:\n"
    "                command = usb.read(1)\n"
    "                if command == b'F':\n"
    "                    jpg = img.compress(quality=30)\n"
    "                    data = jpg.bytearray()\n"
    "                    usb.send(struct.pack('<I', len(data)))\n"
    "                    usb.send(data)\n"
    "                elif command == b'\\x03':\n"
    "                    raise KeyboardInterrupt\n"
    "            except Exception:\n"
    "                pass\n"
)
new = (
    "        now = utime.ticks_ms()\n"
    "        if utime.ticks_diff(now, last_stream_ms) > 180:\n"
    "            last_stream_ms = now\n"
    "            try:\n"
    "                jpg = img.compress(quality=30)\n"
    "                data = jpg.bytearray()\n"
    "                usb.send(struct.pack('<I', len(data)))\n"
    "                usb.send(data)\n"
    "            except Exception:\n"
    "                pass\n"
)
print("OLD_PRESENT", old in text)
if old in text:
    text = text.replace(old, new, 1)

main_old = "def main():\n    global target_color_appear_count\n"
main_new = "def main():\n    global target_color_appear_count, last_stream_ms\n    last_stream_ms = 0\n"
print("MAIN_PRESENT", main_old in text)
if main_old in text:
    text = text.replace(main_old, main_new, 1)

path.write_text(text, encoding="utf-8")
print("LEN", len(text), "CONTINUOUS", "last_stream_ms" in text)
