from __future__ import annotations

import hashlib
import hmac
import secrets
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "pcp_admin_session"
SETUP_CSRF_COOKIE_NAME = "pcp_setup_csrf"
MAX_USERNAME_LENGTH = 64
MAX_PASSWORD_LENGTH = 256
_SETUP_CSRF_MAX_AGE = 60 * 30
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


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


def _origin_tuple(raw_url: str) -> tuple[str, str, int] | None:
    if not raw_url or raw_url.strip().lower() == "null":
        return None
    try:
        parsed = urlparse(raw_url.strip())
        port = parsed.port
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        return None
    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    return (scheme, parsed.hostname.lower(), effective_port)


def _verify_same_origin(request: Request, app_base_url: str = "") -> None:
    allowed_origins: set[tuple[str, str, int]] = set()
    req_origin = _origin_tuple(str(request.url))
    if req_origin is not None:
        allowed_origins.add(req_origin)
    if app_base_url:
        cfg_origin = _origin_tuple(app_base_url)
        if cfg_origin is not None:
            allowed_origins.add(cfg_origin)
    if not allowed_origins:
        raise HTTPException(status_code=403, detail="Cross-origin setup request blocked.")
    origin = request.headers.get("origin")
    if origin is not None:
        if _origin_tuple(origin) not in allowed_origins:
            raise HTTPException(status_code=403, detail="Cross-origin setup request blocked.")
        return
    referer = request.headers.get("referer")
    if referer is not None:
        if _origin_tuple(referer) not in allowed_origins:
            raise HTTPException(status_code=403, detail="Cross-origin setup request blocked.")


def verify_setup_csrf(
    request: Request,
    form_csrf: str,
    secret_key: str,
    app_base_url: str = "",
) -> None:
    _verify_same_origin(request, app_base_url=app_base_url)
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
    if not password or len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH:
        return None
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


def credential_fingerprint(secret_key: str, active_credential: str) -> str:
    """Return a keyed short digest of the active credential so password changes revoke sessions."""
    return hmac.new(
        secret_key.encode("utf-8"),
        active_credential.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:16]


def create_session_cookie(
    response: Response,
    username: str,
    settings: Settings,
    secret_key: str | None = None,
    csrf_token: str | None = None,
    session_version: int = 1,
    password_fp: str = "",
) -> str:
    token_csrf = csrf_token or secrets.token_urlsafe(24)
    key = secret_key or settings.secret_key
    payload = {"u": username, "csrf": token_csrf, "v": int(session_version)}
    if password_fp:
        payload["pf"] = password_fp
    token = _serializer(key).dumps(payload)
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
    expected_session_version: int | None = None,
    expected_password_fp: str | None = None,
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
    if expected_session_version is not None:
        try:
            cookie_version = int(payload.get("v", 1))
        except (TypeError, ValueError):
            return None
        if cookie_version != expected_session_version:
            return None
    if expected_password_fp:
        cookie_fp = str(payload.get("pf", ""))
        if not cookie_fp or not secrets.compare_digest(
            cookie_fp.encode("utf-8"), expected_password_fp.encode("utf-8")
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
