"""Create private local settings without echoing secrets or passing them in argv."""
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

from argon2 import PasswordHasher


def main():
    if not sys.stdin.isatty():
        sys.exit("Use an interactive Terminal.")
    path = Path(".env")
    if path.exists():
        sys.exit("Existing .env preserved. Move it to a private backup before reconfiguring.")
    username = input("Choose administrator username (letters, digits, dot, dash or underscore): ")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
        sys.exit("Invalid username.")
    password = getpass.getpass("Choose a unique password (15–128 characters): ")
    if not 15 <= len(password) <= 128 or password != getpass.getpass("Repeat password: "):
        sys.exit("Check length and matching passwords. Run again.")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        print(f"ADMIN_USERNAME={username}", file=f)
        print(f"ADMIN_PASSWORD_HASH={PasswordHasher().hash(password)}", file=f)
        print(f"SESSION_SECRET={secrets.token_urlsafe(48)}", file=f)
        print("APP_ORIGIN=http://127.0.0.1:8000", file=f)
    print("Administrator configured. Refresh the login page.")


if __name__ == "__main__":
    main()
