"""Process-local browser session for the loopback Story-Dubber API."""

import hmac
import ipaddress
import secrets
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse

COOKIE_NAME = "story_dubber_session"
HEADER_NAME = "x-story-dubber-csrf"
_SESSION = secrets.token_urlsafe(48)
_CSRF = secrets.token_urlsafe(48)


def local_client(host: str) -> bool:
    if host == "testclient":  # Starlette in-process regression clients.
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def allowed_host(host: str) -> bool:
    try:
        parsed = urlsplit("http://" + host)
        return parsed.hostname in ("localhost", "127.0.0.1", "::1", "testserver") and not parsed.username and not parsed.password
    except ValueError:
        return False


def same_origin(request) -> bool:
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site", "").lower() in ("cross-site", "same-site"):
        return False
    if not origin:
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme == request.url.scheme and parsed.netloc.lower() == request.headers.get("host", "").lower()
    except ValueError:
        return False


def bootstrap(request):
    if not same_origin(request):
        return JSONResponse({"detail": "Invalid browser origin"}, status_code=403)
    response = JSONResponse({"csrf_token": _CSRF})
    response.set_cookie(COOKIE_NAME, _SESSION, httponly=True, secure=False, samesite="strict", path="/")
    response.headers["Cache-Control"] = "no-store"
    return response


def authorized(request) -> bool:
    if not same_origin(request):
        return False
    supplied = request.cookies.get(COOKIE_NAME, "")
    if not supplied or not hmac.compare_digest(supplied, _SESSION):
        return False
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        csrf = request.headers.get(HEADER_NAME, "")
        return bool(csrf) and hmac.compare_digest(csrf, _CSRF)
    return True
