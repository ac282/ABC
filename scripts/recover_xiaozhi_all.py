from pathlib import Path
import re

root = Path(r"C:\Users\Lenovo\.dsh\storages\session_projcache\sessions")
pattern = re.compile(r"api\.xiaozhi\.me/mcp/\?token=([A-Za-z0-9._~-]{20,})")
found = []
for path in root.glob("*.json"):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for match in pattern.finditer(text):
        token = match.group(1)
        if token not in found:
            found.append(token)
            print("FOUND_IN", path.name, "TOKEN_LEN", len(token), flush=True)
print("TOTAL", len(found), flush=True)
if found:
    url = "wss://api.xiaozhi.me/mcp/?token=" + found[-1]
    out = Path(r"D:\机械臂操控系统\.xiaozhi_mcp_url")
    out.write_text(url, encoding="utf-8")
    print("WROTE", out, "LEN", len(url), flush=True)
else:
    print("NO_TOKEN", flush=True)
