from __future__ import annotations

import hashlib
import secrets
import threading
import time
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "pcp_admin_session"
SETUP_CSRF_COOKIE_NAME = "pcp_setup_csrf"
_SETUP_CSRF_MAX_AGE = 60 * 30
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


class LoginRateLimiter:
    """In-memory sliding-window rate limiter for failed admin logins."""

    def __init__(
        self,
        window_seconds: int = 300,
        max_per_ip_user: int = 5,
        max_per_ip: int = 15,
    ) -> None:
        self.window_seconds = window_seconds
        self.max_per_ip_user = max_per_ip_user
        self.max_per_ip = max_per_ip
        self._lock = threading.Lock()
        self._by_ip_user: dict[tuple[str, str], list[float]] = {}
        self._by_ip: dict[str, list[float]] = {}

    def _prune(self, timestamps: list[float], now: float) -> list[float]:
        cutoff = now - self.window_seconds
        return [t for t in timestamps if t > cutoff]

    def _maybe_evict(self, now: float) -> None:
        if len(self._by_ip_user) > 2048:
            self._by_ip_user = {
                k: pruned
                for k, v in self._by_ip_user.items()
                if (pruned := self._prune(v, now))
            }
        if len(self._by_ip) > 2048:
            self._by_ip = {
                k: pruned
                for k, v in self._by_ip.items()
                if (pruned := self._prune(v, now))
            }

    def check(self, ip: str, username: str) -> int:
        """Return Retry-After seconds (>0) if blocked, or 0 if allowed."""
        now = time.monotonic()
        key = (ip, username.lower())
        with self._lock:
            pair_hits = self._prune(self._by_ip_user.get(key, []), now)
            ip_hits = self._prune(self._by_ip.get(ip, []), now)
            if pair_hits:
                self._by_ip_user[key] = pair_hits
            else:
                self._by_ip_user.pop(key, None)
            if ip_hits:
                self._by_ip[ip] = ip_hits
            else:
                self._by_ip.pop(ip, None)

            retry = 0
            if len(pair_hits) >= self.max_per_ip_user:
                retry = max(retry, int(self.window_seconds - (now - pair_hits[0])) + 1)
            if len(ip_hits) >= self.max_per_ip:
                retry = max(retry, int(self.window_seconds - (now - ip_hits[0])) + 1)
            return max(0, retry)

    def record_failure(self, ip: str, username: str) -> None:
        now = time.monotonic()
        key = (ip, username.lower())
        with self._lock:
            self._maybe_evict(now)
            pair_hits = self._prune(self._by_ip_user.get(key, []), now)
            pair_hits.append(now)
            self._by_ip_user[key] = pair_hits

            ip_hits = self._prune(self._by_ip.get(ip, []), now)
            ip_hits.append(now)
            self._by_ip[ip] = ip_hits

    def reset(self, ip: str, username: str) -> None:
        key = (ip, username.lower())
        with self._lock:
            self._by_ip_user.pop(key, None)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password_hash(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=len(expected),
    )
    return secrets.compare_digest(derived, expected)


def _serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="pcp-admin-session-v1")


def _setup_csrf_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="pcp-setup-csrf-v1")


def create_setup_csrf_cookie(
    response: Response,
    settings: Settings,
    secret_key: str,
    token: str | None = None,
) -> str:
    raw_token = token or secrets.token_urlsafe(24)
    signed = _setup_csrf_serializer(secret_key).dumps({"csrf": raw_token})
    response.set_cookie(
        key=SETUP_CSRF_COOKIE_NAME,
        value=signed,
        max_age=_SETUP_CSRF_MAX_AGE,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/admin/setup",
    )
    return raw_token


def clear_setup_csrf_cookie(response: Response) -> None:
    response.delete_cookie(key=SETUP_CSRF_COOKIE_NAME, path="/admin/setup")


def _verify_same_origin(request: Request) -> None:
    expected_host = request.url.netloc.lower()
    origin = request.headers.get("origin")
    if origin is not None:
        if origin == "null" or urlparse(origin).netloc.lower() != expected_host:
            raise HTTPException(status_code=403, detail="Cross-origin setup request blocked.")
        return
    referer = request.headers.get("referer")
    if referer is not None:
        if urlparse(referer).netloc.lower() != expected_host:
            raise HTTPException(status_code=403, detail="Cross-origin setup request blocked.")


def verify_setup_csrf(
    request: Request,
    form_csrf: str,
    secret_key: str,
) -> None:
    _verify_same_origin(request)
    cookie_val = request.cookies.get(SETUP_CSRF_COOKIE_NAME)
    if not cookie_val or not form_csrf:
        raise HTTPException(status_code=403, detail="Invalid or missing setup CSRF token.")
    try:
        payload = _setup_csrf_serializer(secret_key).loads(
            cookie_val, max_age=_SETUP_CSRF_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        raise HTTPException(status_code=403, detail="Invalid or expired setup CSRF token.")
    expected = str(payload.get("csrf", "")) if isinstance(payload, dict) else ""
    if not expected or not secrets.compare_digest(
        expected.encode("utf-8"), form_csrf.encode("utf-8")
    ):
        raise HTTPException(status_code=403, detail="Invalid or missing setup CSRF token.")


def verify_credentials(
    username: str,
    password: str,
    settings: Settings,
    db_account: dict[str, str] | None = None,
) -> str | None:
    """Return authenticated username on success, or None."""
    if db_account and db_account.get("username") and db_account.get("password_hash"):
        user_ok = secrets.compare_digest(
            username.encode("utf-8"),
            db_account["username"].encode("utf-8"),
        )
        pass_ok = verify_password_hash(password, db_account["password_hash"])
        return db_account["username"] if (user_ok and pass_ok) else None

    if settings.has_env_admin_password:
        user_ok = secrets.compare_digest(
            username.encode("utf-8"),
            settings.admin_username.encode("utf-8"),
        )
        pass_ok = secrets.compare_digest(
            password.encode("utf-8"),
            settings.admin_password.encode("utf-8"),
        )
        return settings.admin_username if (user_ok and pass_ok) else None

    return None


def create_session_cookie(
    response: Response,
    username: str,
    settings: Settings,
    secret_key: str | None = None,
    csrf_token: str | None = None,
) -> str:
    token_csrf = csrf_token or secrets.token_urlsafe(24)
    key = secret_key or settings.secret_key
    token = _serializer(key).dumps({"u": username, "csrf": token_csrf})
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return token_csrf


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_admin_session(
    request: Request,
    settings: Settings,
    expected_username: str | None = None,
    secret_key: str | None = None,
) -> dict | None:
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
    if not cookie_val:
        return None
    key = secret_key or getattr(request.app.state, "signing_secret", None) or settings.secret_key
    try:
        payload = _serializer(key).loads(cookie_val, max_age=settings.session_max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict):
        return None
    target_user = expected_username if expected_username is not None else settings.admin_username
    if not target_user or not secrets.compare_digest(
        str(payload.get("u", "")).encode("utf-8"),
        target_user.encode("utf-8"),
    ):
        return None
    if not payload.get("csrf"):
        return None
    return payload


def verify_csrf(request: Request, session: dict, form_csrf: str | None = None) -> None:
    expected = str(session.get("csrf", ""))
    provided = request.headers.get("X-CSRF-Token") or (form_csrf or "")
    if not expected or not provided or not secrets.compare_digest(
        expected.encode("utf-8"), provided.encode("utf-8")
    ):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token.")
