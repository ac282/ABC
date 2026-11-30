from pathlib import Path
import re

files = [
    Path(r"C:\Users\Lenovo\.dsh\storages\session_projcache\sessions\session-0511bd05-1b40-49c5-b7a0-cec95fcd32cc.json"),
    Path(r"C:\Users\Lenovo\.dsh\storages\session_projcache\sessions\session-6e6998f6-ece3-49cd-9925-1d619dd6f0a4.json"),
    Path(r"C:\Users\Lenovo\.dsh\storages\session_projcache\sessions\session-ea1e3d71-c845-4d8f-ad01-0b2896faa8aa.json"),
]
pattern = re.compile(r"wss:(?:\\/\\/|//)api\.xiaozhi\.me/mcp/\?token=([A-Za-z0-9._~-]+)")
found = []
for path in files:
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    for match in pattern.finditer(text):
        token = match.group(1)
        if len(token) > 20 and token not in found:
            found.append(token)
print("FOUND_COUNT", len(found))
if found:
    # Use the last valid token found in the cache.
    token = found[-1]
    url = "wss://api.xiaozhi.me/mcp/?token=" + token
    out = Path(r"D:\机械臂操控系统\.xiaozhi_mcp_url")
    out.write_text(url, encoding="utf-8")
    print("WROTE", out, "LEN", len(url))
else:
    print("NO_TOKEN")
