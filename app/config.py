from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv(override=False)


PLACEHOLDER_ADMIN_PASSWORDS = frozenset({"", "change-me-to-a-strong-password"})
PLACEHOLDER_SECRET_KEYS = frozenset({"", "change-me-to-a-long-random-secret-key"})


@dataclass(frozen=True)
class Settings:
    agency_name: str
    agency_contact: str
    whatsapp_number: str
    admin_username: str
    admin_password: str
    secret_key: str
    app_base_url: str
    database_path: str
    cookie_secure: bool
    seed_demo: bool
    session_max_age: int
    setup_token: str = ""
    allowed_hosts: tuple[str, ...] = ()
    demo_mode: bool = False
    demo_reset_minutes: int = 30

    @property
    def has_env_admin_password(self) -> bool:
        return self.admin_password.strip() not in PLACEHOLDER_ADMIN_PASSWORDS

    @property
    def has_explicit_secret_key(self) -> bool:
        return self.secret_key.strip() not in PLACEHOLDER_SECRET_KEYS

    @property
    def has_setup_token(self) -> bool:
        return bool(self.setup_token.strip())


def _parse_allowed_hosts(raw: str) -> tuple[str, ...]:
    hosts = [item.strip() for item in (raw or "").split(",") if item.strip()]
    return tuple(hosts)


def _parse_positive_int(raw: str, default: int) -> int:
    try:
        val = int((raw or "").strip())
        return val if val > 0 else default
    except ValueError:
        return default


def load_settings() -> Settings:
    return Settings(
        agency_name=os.getenv("AGENCY_NAME", "Briefline").strip() or "Briefline",
        agency_contact=os.getenv("AGENCY_CONTACT", "contact@example.com").strip(),
        whatsapp_number=os.getenv("AGENCY_WHATSAPP", "").strip(),
        admin_username=os.getenv("ADMIN_USERNAME", "admin").strip() or "admin",
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        secret_key=os.getenv("SECRET_KEY", ""),
        app_base_url=os.getenv("APP_BASE_URL", "").strip().rstrip("/"),
        database_path=os.getenv("DATABASE_PATH", "./data/portal.db").strip() or "./data/portal.db",
        cookie_secure=os.getenv("COOKIE_SECURE", "false").strip().lower() in ("1", "true", "yes"),
        seed_demo=os.getenv("SEED_DEMO", "false").strip().lower() in ("1", "true", "yes"),
        session_max_age=_parse_positive_int(os.getenv("SESSION_MAX_AGE", ""), 60 * 60 * 24 * 7),
        setup_token=os.getenv("SETUP_TOKEN", "").strip(),
        allowed_hosts=_parse_allowed_hosts(os.getenv("ALLOWED_HOSTS", "")),
        demo_mode=os.getenv("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes"),
        demo_reset_minutes=_parse_positive_int(os.getenv("DEMO_RESET_MINUTES", ""), 30),
    )
