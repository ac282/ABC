import os
from pathlib import Path

roots = [Path("C:/Users/Lenovo"), Path("D:/")]
exts = {".ino", ".c", ".cpp", ".h", ".hpp", ".py", ".txt", ".md", ".json", ".yaml", ".yml"}
skip_names = {"node_modules", ".git", ".venv", "site-packages", "AppData", "esp-idf", "managed_components", "build", "deepseekH", "deepseekH.new-{6513EF7F-FF21-4D95-8005-72BDDACB7205}", "机械臂操控系统", "win7虚拟机", "VMware 17 Pro", "Steam", "CloudMusic", "网易云音乐", "夸克网盘", "百度网盘", "微信", "ProgramData", ".dsh", "__pycache__"}
needles = ("main init ok", "bias1=10", "bias1=%d", "bias1 =", "bias1=")
hits = []
scanned = 0

for root in roots:
    if not root.exists():
        continue
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_names and not d.startswith(".git")]
        for filename in filenames:
            path = Path(dirpath) / filename
            if path.suffix.lower() not in exts:
                continue
            try:
                if path.stat().st_size > 2_000_000:
                    continue
                scanned += 1
                text = path.read_text(encoding="utf-8", errors="ignore")
            except (OSError, PermissionError):
                continue
            for needle in needles:
                if needle in text:
                    hits.append((str(path), needle))
                    print("HIT", path, "|", needle, flush=True)
                    break
        if scanned > 400000:
            break
print("DONE scanned", scanned, "hits", len(hits), flush=True)
