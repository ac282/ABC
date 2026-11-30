from pathlib import Path
import os

roots = [Path(r"D:\机械臂操控系统")]
home = Path.home()
for candidate in [home / ".xiaozhi", home / ".config", home / ".dsh"]:
    if candidate.exists():
        roots.append(candidate)

print("ENV_HAS_URL", bool(os.environ.get("XIAOZHI_MCP_URL")))
for root in roots:
    if not root.exists():
        continue
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if any(part in {".venv", "node_modules", ".git", "dist", "__pycache__"} for part in p.parts):
            continue
        if p.stat().st_size > 2_000_000:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "XIAOZHI_MCP_URL" in text or "api.xiaozhi.me/mcp" in text:
            print("MATCH", p)
