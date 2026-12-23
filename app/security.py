"""Single-worker, server-side administrator sessions."""
import asyncio
import hmac
import os
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from app.routes.pages import templates

sessions = {}
failures = []
lock = asyncio.Lock()
TTL = 1800
COOKIE = "invoicecloud_session"


def error(code, message):
    return JSONResponse({"detail": message}, status_code=code)


def digest(value):
    return hmac.digest(os.environ["SESSION_SECRET"].encode(), value.encode(), "sha256")


def verify(username, password):
    try:
        valid = PasswordHasher().verify(os.environ["ADMIN_PASSWORD_HASH"], password)
        return valid and secrets.compare_digest(username.encode(), os.environ["ADMIN_USERNAME"].encode())
    except (InvalidHashError, VerificationError):
        return False


async def login(request, secure):
    try:
        data = await request.json()
    except ValueError:
        data = None
    async with lock:
        now = time.monotonic()
        failures[:] = [t for t in failures if now - t < 60]
        if len(failures) >= 5:
            return error(429, "Too many attempts. Try again in one minute.")
        if not (isinstance(data, dict) and all(isinstance(data.get(k), str) and
                0 < len(data[k]) <= 128 for k in ("username", "password"))
                and await run_in_threadpool(verify, data["username"], data["password"])):
            failures.append(now)
            return error(401, "Incorrect username or password.")
        failures.clear()
        sessions.pop(digest(request.cookies.get(COOKIE, "")), None)
        token = secrets.token_urlsafe(32)
        sessions[digest(token)] = now + TTL
        response = JSONResponse({"ok": True})
        response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, secure=secure, samesite="strict")
        return response


async def gate(request: Request, call_next):
    path = request.url.path
    if path == "/health" or path.startswith("/static/"):
        return await call_next(request)
    origin = os.getenv("APP_ORIGIN", "")
    secure = origin.startswith("https://")
    if not ((secure or origin in {"http://127.0.0.1:8000", "http://127.0.0.1:8001"}) and os.getenv("ADMIN_USERNAME")
            and os.getenv("ADMIN_PASSWORD_HASH", "").startswith("$argon2id$")
            and len(os.getenv("SESSION_SECRET", "")) >= 32):
        return error(503, "Administrator configuration required.")
    if request.headers.get("host") != origin.split("://", 1)[1]:
        return error(400, "Invalid host.")
    if path == "/login" and request.method == "GET":
        return templates.TemplateResponse(request, "login.html")
    now = time.monotonic()
    for key in list(sessions):
        if sessions[key] <= now:
            sessions.pop(key)
    key = digest(request.cookies.get(COOKIE, ""))
    signing_in = path == "/login" and request.method == "POST"
    if not signing_in and key not in sessions:
        if path.startswith("/api") or path == "/calculate" or request.method != "GET":
            return error(401, "Sign in required.")
        return RedirectResponse("/login", 303)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.getlist("origin") != [origin]:
            return error(403, "Invalid request origin.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > (4096 if signing_in else 524288):
                return error(413, "Request too large.")
        request._body = bytes(body)
        if signing_in:
            return await login(request, secure)
        if path == "/logout" and request.method == "POST":
            sessions.pop(key, None)
            response = RedirectResponse("/login", 303)
            response.delete_cookie(COOKIE, secure=secure, httponly=True, samesite="strict")
            return response
    return await call_next(request)


async def protect(request, call_next):
    try:
        response = await gate(request, call_next)
    except Exception:
        response = error(500, "Unable to complete this request.")
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                             "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
                             "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return response
