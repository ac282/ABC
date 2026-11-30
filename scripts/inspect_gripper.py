from pathlib import Path
p=Path(r"D:\机械臂操控系统\web\src\three\armScene.js")
lines=p.read_text(encoding="utf-8").splitlines()
for i in range(880, 925):
    print(f"{i+1}: {lines[i]}")
