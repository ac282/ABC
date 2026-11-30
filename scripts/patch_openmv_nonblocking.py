from pathlib import Path

path = Path(r"F:\main.py")
text = path.read_text(encoding="utf-8")
print("BEFORE", len(text))

old_send = """def uart3_send(send_data):
    global uart3
    uart3.write(send_data)
"""
new_send = """def uart3_send(send_data):
    # UART3 is intentionally not written while the host controls the arm over
    # USB/REPL. A full UART3 TX buffer blocks this loop and freezes the camera.
    return
"""
if old_send not in text:
    print("SEND_FUNC_NOT_FOUND")
else:
    text = text.replace(old_send, new_send, 1)

old_usb = """        if usb.any():
            try:
                if usb.read(1) == b'F':
                    jpg = img.compress(quality=30)
                    data = jpg.bytearray()
                    usb.send(struct.pack('<I', len(data)))
                    usb.send(data)
            except Exception:
                pass
"""
new_usb = """        if usb.any():
            try:
                command = usb.read(1)
                if command == b'F':
                    jpg = img.compress(quality=30)
                    data = jpg.bytearray()
                    usb.send(struct.pack('<I', len(data)))
                    usb.send(data)
                elif command == b'\x03':
                    raise KeyboardInterrupt
            except Exception:
                pass
"""
if old_usb not in text:
    print("USB_BLOCK_NOT_FOUND")
else:
    text = text.replace(old_usb, new_usb, 1)

path.write_text(text, encoding="utf-8")
print("AFTER", len(text))
