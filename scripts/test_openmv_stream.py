import urllib.request

for path in ("/snapshot", "/stream"):
    print("URL", path, flush=True)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8101" + path, timeout=4) as response:
            print("STATUS", response.status, "CT", response.headers.get("Content-Type"), flush=True)
            data = response.read(300)
            print("BYTES", len(data), repr(data[:160]), flush=True)
    except Exception as exc:
        print("FAIL", type(exc).__name__, exc, flush=True)
