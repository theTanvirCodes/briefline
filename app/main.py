from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import hashlib
import logging
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import Settings, load_settings
from app.database import (
    get_admin_account,
    get_db,
    get_or_create_session_secret,
    init_db,
    save_workspace_settings,
)
from app.models import PROJECT_STATUSES, format_date_short, format_timestamp
from app.routes import admin, portal
from app.seed import reset_demo_data, seed_demo_data

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger("briefline.startup")

ADMIN_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "object-src 'none'; "
        "form-action 'self'"
    ),
}


def _compute_asset_version() -> str:
    h = hashlib.sha256()
    for rel in ("static/css/styles.css", "static/js/admin.js", "static/favicon.svg"):
        p = BASE_DIR / rel
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:8]


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(cfg.database_path)
        with get_db(cfg.database_path) as conn:
            if cfg.has_explicit_secret_key:
                _app.state.signing_secret = cfg.secret_key
                if len(cfg.secret_key.strip()) < 32:
                    logger.warning(
                        "SECRET_KEY is shorter than 32 characters. "
                        "Use at least 32 random bytes in production."
                    )
            else:
                _app.state.signing_secret = get_or_create_session_secret(conn)
                logger.warning(
                    "SECRET_KEY is not set; using auto-generated secret stored in SQLite. "
                    "Set an external SECRET_KEY in .env for production deployments."
                )
            if (
                not cfg.demo_mode
                and not cfg.has_env_admin_password
                and get_admin_account(conn) is None
                and not cfg.has_setup_token
            ):
                logger.warning(
                    "First-run setup is open at /admin/setup without a SETUP_TOKEN. "
                    "Complete setup immediately or set ADMIN_PASSWORD / SETUP_TOKEN before exposing publicly."
                )
            if cfg.demo_mode:
                save_workspace_settings(conn, setup_completed=True)
        if cfg.app_base_url.lower().startswith("https://") and not cfg.cookie_secure:
            logger.warning(
                "APP_BASE_URL uses https:// but COOKIE_SECURE is false. "
                "Set COOKIE_SECURE=true in production."
            )
        if cfg.demo_mode:
            _app.state.demo_credential = (
                cfg.admin_password if cfg.has_env_admin_password else secrets.token_urlsafe(24)
            )
            seed_demo_data(cfg.database_path)
        elif cfg.seed_demo:
            seed_demo_data(cfg.database_path)

        reset_task: asyncio.Task | None = None
        if cfg.demo_mode and cfg.demo_reset_minutes > 0:
            async def _demo_reset_loop():
                interval = cfg.demo_reset_minutes * 60
                while True:
                    await asyncio.sleep(interval)
                    try:
                        reset_demo_data(
                            cfg.database_path,
                            default_contact=cfg.agency_contact,
                            default_whatsapp=cfg.whatsapp_number,
                        )
                        logger.info("Reset live demo workspace data.")
                    except Exception:
                        logger.exception("Failed to reset live demo workspace data.")

            reset_task = asyncio.create_task(_demo_reset_loop())

        try:
            yield
        finally:
            if reset_task is not None:
                reset_task.cancel()
                try:
                    await reset_task
                except asyncio.CancelledError:
                    pass

    application = FastAPI(
        title="Briefline",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    if cfg.allowed_hosts:
        effective_hosts = list(dict.fromkeys([*cfg.allowed_hosts, "127.0.0.1", "localhost"]))
        application.add_middleware(TrustedHostMiddleware, allowed_hosts=effective_hosts)

    @application.middleware("http")
    async def apply_default_security_headers(request: Request, call_next):
        response = await call_next(request)
        if "x-frame-options" not in response.headers:
            for header, value in ADMIN_SECURITY_HEADERS.items():
                response.headers.setdefault(header, value)
        if not request.url.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store, private")
        return response

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    templates.env.filters["format_ts"] = format_timestamp
    templates.env.filters["format_date"] = format_date_short
    templates.env.globals["PROJECT_STATUSES"] = PROJECT_STATUSES
    templates.env.globals["asset_v"] = _compute_asset_version()
    templates.env.globals["demo_mode"] = cfg.demo_mode
    templates.env.globals["demo_reset_minutes"] = cfg.demo_reset_minutes

    application.state.settings = cfg
    application.state.templates = templates

    application.mount(
        "/static",
        StaticFiles(directory=str(BASE_DIR / "static")),
        name="static",
    )

    application.include_router(admin.router)
    application.include_router(portal.router)

    @application.get("/", include_in_schema=False)
    async def root_redirect():
        return RedirectResponse(url="/admin", status_code=303)

    @application.get("/health", include_in_schema=False)
    async def healthcheck():
        return JSONResponse({"status": "ok"})

    return application


app = create_app()
