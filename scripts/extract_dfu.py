import tarfile
from pathlib import Path

src = Path(r"D:\机械臂操控系统\tools\dfu-util-0.11-binaries.tar.xz")
out = Path(r"D:\机械臂操控系统\tools\dfu-util")
out.mkdir(parents=True, exist_ok=True)
with tarfile.open(src, "r:xz") as tf:
    names = tf.getnames()
    print("ENTRIES", len(names))
    for n in names:
        print(n)
    tf.extractall(out)
print("DONE", out)
