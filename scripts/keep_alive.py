"""Keep-alive pinger to prevent Instabox 30-minute idle auto-pause during a demo."""

import os
import time
import urllib.error
import urllib.request
from datetime import datetime

TARGET_URL = os.getenv(
    "KEEP_ALIVE_URL",
    "https://3000-agrdag7houewvjpnzxe3jz4ae4.instabox.tech/api/health",
)
INTERVAL_SECONDS = int(os.getenv("KEEP_ALIVE_INTERVAL", "300"))  # 5 minutes
INSTABOX_API_KEY = os.getenv("INSTABOX_API_KEY", "")


def ping() -> None:
    headers = {"User-Agent": "Pharmsight-KeepAlive/1.0"}
    if INSTABOX_API_KEY:
        headers["X-API-Key"] = INSTABOX_API_KEY

    req = urllib.request.Request(TARGET_URL, headers=headers, method="GET")
    now = datetime.now().strftime("%H:%M:%S")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"[{now}] OK ({resp.status}) -> {TARGET_URL}", flush=True)
    except urllib.error.HTTPError as exc:
        # 401/404 still counts as active HTTP traffic and resets the idle timer
        print(f"[{now}] HTTP {exc.code} -> {TARGET_URL}", flush=True)
    except Exception as exc:
        print(f"[{now}] ERROR: {exc}", flush=True)


if __name__ == "__main__":
    print(f"Pinging {TARGET_URL} every {INTERVAL_SECONDS}s (Ctrl+C to stop)...")
    while True:
        ping()
        time.sleep(INTERVAL_SECONDS)
