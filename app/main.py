from __future__ import annotations

from contextlib import asynccontextmanager
import hashlib
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import LoginRateLimiter
from app.config import Settings, load_settings
from app.database import get_db, get_or_create_session_secret, init_db
from app.models import PROJECT_STATUSES, format_date_short, format_timestamp
from app.routes import admin, portal
from app.seed import seed_demo_data

BASE_DIR = Path(__file__).resolve().parent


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
        if cfg.has_explicit_secret_key:
            _app.state.signing_secret = cfg.secret_key
        else:
            with get_db(cfg.database_path) as conn:
                _app.state.signing_secret = get_or_create_session_secret(conn)
        if cfg.seed_demo:
            seed_demo_data(cfg.database_path)
        yield

    application = FastAPI(
        title="Briefline",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    templates.env.filters["format_ts"] = format_timestamp
    templates.env.filters["format_date"] = format_date_short
    templates.env.globals["PROJECT_STATUSES"] = PROJECT_STATUSES
    templates.env.globals["asset_v"] = _compute_asset_version()

    application.state.settings = cfg
    application.state.templates = templates
    application.state.login_limiter = LoginRateLimiter()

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
