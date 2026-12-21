from __future__ import annotations

import hashlib
import secrets
from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "pcp_admin_session"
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
