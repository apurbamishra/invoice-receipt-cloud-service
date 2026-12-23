"""Local-only launcher. Load the private settings without shell expansion."""
import os
from pathlib import Path
import time

import uvicorn

if __name__ == "__main__":
    settings = Path(".env")
    if not settings.exists():
        print("Waiting for administrator setup in another Terminal.", flush=True)
    while not settings.exists():
        time.sleep(1)
    if settings.stat().st_mode & 0o077:
        raise SystemExit("Restrict .env permissions to 600.")
    for line in settings.read_text().splitlines():
        key, _, value = line.partition("=")
        if key in {"ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "SESSION_SECRET", "APP_ORIGIN"}:
            os.environ[key] = value
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, access_log=False)
