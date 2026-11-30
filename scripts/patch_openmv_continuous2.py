from pathlib import Path

path = Path(r"F:\main.py")
text = path.read_text(encoding="utf-8")
start_marker = "        # === AXIS camera stream"
end_marker = "        # 循环几种颜色阈值"
start = text.find(start_marker)
end = text.find(end_marker)
print("START", start, "END", end)
if start < 0 or end < 0 or end <= start:
    raise SystemExit("MARKERS_NOT_FOUND")
new_block = (
    "        now = utime.ticks_ms()\n"
    "        if utime.ticks_diff(now, last_stream_ms) > 180:\n"
    "            last_stream_ms = now\n"
    "            try:\n"
    "                jpg = img.compress(quality=30)\n"
    "                data = jpg.bytearray()\n"
    "                usb.send(struct.pack('<I', len(data)))\n"
    "                usb.send(data)\n"
    "            except Exception:\n"
    "                pass\n\n"
)
text = text[:start] + new_block + text[end:]
path.write_text(text, encoding="utf-8")
print("PATCHED", len(text))
for line in text.splitlines():
    if "last_stream_ms" in line or "usb.send" in line or "utime.ticks" in line:
        print(line)
