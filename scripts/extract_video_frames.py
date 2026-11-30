import subprocess
import imageio_ffmpeg
from pathlib import Path
from PIL import Image, ImageDraw

video = Path(r"C:\Users\Lenovo\Desktop\1568202791.mp4")
out = Path(r"D:\机械臂操控系统\artifacts\grasp_frames")
out.mkdir(parents=True, exist_ok=True)
for old in out.glob("*.jpg"):
    old.unlink()
ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
cmd = [ffmpeg, "-y", "-i", str(video), "-vf", "fps=1,scale=640:-1", str(out / "frame_%03d.jpg")]
result = subprocess.run(cmd, capture_output=True, text=True)
print("EXIT", result.returncode)
print(result.stderr[-1200:])
files = sorted(out.glob("frame_*.jpg"))
print("FRAMES", len(files))
thumbs = []
for path in files:
    img = Image.open(path).convert("RGB")
    img.thumbnail((400, 225))
    tile = Image.new("RGB", (400, 250), (20, 20, 20))
    tile.paste(img, ((400 - img.width) // 2, 0))
    ImageDraw.Draw(tile).text((6, 230), path.stem, fill=(255, 255, 255))
    thumbs.append(tile)
if thumbs:
    cols = 3
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 400, rows * 250), (10, 10, 10))
    for i, tile in enumerate(thumbs):
        sheet.paste(tile, ((i % cols) * 400, (i // cols) * 250))
    sheet.save(r"D:\机械臂操控系统\artifacts\grasp_contact.jpg", quality=88)
    print("SHEET", sheet.size)
