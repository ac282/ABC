import hashlib
import time
import urllib.request

for i in range(5):
    with urllib.request.urlopen("http://127.0.0.1:8101/snapshot", timeout=4) as response:
        data = response.read()
    print(i, len(data), hashlib.sha256(data).hexdigest()[:16], flush=True)
    time.sleep(0.8)
