from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.auth import (
    MAX_PASSWORD_LENGTH,
    MAX_USERNAME_LENGTH,
    _verify_same_origin,
    clear_session_cookie,
    clear_setup_csrf_cookie,
    create_session_cookie,
    create_setup_csrf_cookie,
    credential_fingerprint,
    get_admin_session,
    hash_password,
    verify_credentials,
    verify_csrf,
    verify_setup_csrf,
)

logger = logging.getLogger("briefline.auth")
from app.database import (
    add_deliverable,
    add_milestone,
    add_update,
    archive_project,
    bump_session_version,
    check_login_rate_limit,
    clear_failed_logins,
    count_projects,
    create_initial_admin_account,
    create_project,
    delete_deliverable,
    delete_milestone,
    delete_project,
    delete_update,
    get_admin_account,
    get_db,
    get_project,
    get_session_version,
    get_workspace_settings,
    list_deliverables,
    list_milestones,
    list_projects,
    list_updates,
    move_milestone,
    record_failed_login,
    restore_milestone,
    restore_update,
    rotate_project_token,
    save_workspace_settings,
    set_milestone_status,
    set_project_link_active,
    toggle_deliverable_status,
    update_admin_account,
    update_project,
    update_project_expiry,
)
from app.models import (
    PROJECT_STATUSES,
    build_whatsapp_snippet,
    compute_progress,
    is_link_expired,
)

router = APIRouter(prefix="/admin")

DEFAULT_STARTER_STEPS = [
    ("Discovery", "Align on scope and deliverables.", "completed"),
    ("Initial draft", "First working version for review.", "in_progress"),
    ("Client review", "Collect feedback and edits.", "pending"),
    ("Revisions", "Apply notes and final checks.", "pending"),
    ("Final delivery", "Hand off files and launch.", "pending"),
]


def _is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request", "").lower() == "true"


def _base_url(request: Request) -> str:
    configured = request.app.state.settings.app_base_url
    if configured:
        return configured
    return str(request.base_url).rstrip("/")


def _portal_url(request: Request, token: str) -> str:
    return f"{_base_url(request)}/p/{token}"


def _signing_secret(request: Request) -> str:
    return getattr(request.app.state, "signing_secret", None) or request.app.state.settings.secret_key


DEMO_MAX_PROJECTS = 20


def _needs_initial_setup(request: Request) -> bool:
    settings = request.app.state.settings
    if settings.demo_mode or settings.has_env_admin_password:
        return False
    with get_db(settings.database_path) as conn:
        return get_admin_account(conn) is None


def _active_admin_state(request: Request) -> tuple[str | None, int, str]:
    settings = request.app.state.settings
    secret = _signing_secret(request)
    with get_db(settings.database_path) as conn:
        account = get_admin_account(conn)
        session_version = get_session_version(conn)
    if account:
        fp = credential_fingerprint(secret, account["password_hash"])
        return account["username"], session_version, fp
    if settings.has_env_admin_password:
        fp = credential_fingerprint(secret, settings.admin_password)
        return settings.admin_username, session_version, fp
    if settings.demo_mode:
        demo_cred = getattr(request.app.state, "demo_credential", "demo")
        fp = credential_fingerprint(secret, demo_cred)
        return settings.admin_username, session_version, fp
    return None, session_version, ""


def _require_admin(request: Request) -> dict | None:
    expected_user, session_version, expected_fp = _active_admin_state(request)
    if not expected_user:
        return None
    return get_admin_session(
        request,
        request.app.state.settings,
        expected_username=expected_user,
        secret_key=_signing_secret(request),
        expected_session_version=session_version,
        expected_password_fp=expected_fp,
    )


def _unauthorized_response(request: Request):
    target = "/admin/setup" if _needs_initial_setup(request) else "/admin/login"
    if _is_htmx(request):
        resp = HTMLResponse("", status_code=401)
        resp.headers["HX-Redirect"] = target
        return resp
    return RedirectResponse(url=target, status_code=303)


def _magic_link_context(request: Request, project: dict, milestones: list[dict], csrf_token: str, flash: str = "") -> dict:
    url = _portal_url(request, project["public_token"])
    expired = is_link_expired(project["link_expires_at"])
    effectively_live = (not project["archived"]) and bool(project["link_active"]) and (not expired)
    return {
        "project": project,
        "portal_url": url,
        "whatsapp_snippet": build_whatsapp_snippet(project, milestones, url),
        "link_expired": expired,
        "link_effectively_live": effectively_live,
        "csrf_token": csrf_token,
        "flash": flash,
    }


@router.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request):
    if not _needs_initial_setup(request):
        target = "/admin" if _require_admin(request) else "/admin/login"
        return RedirectResponse(url=target, status_code=303)
    settings = request.app.state.settings
    setup_csrf = secrets.token_urlsafe(24)
    resp = request.app.state.templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={
            "agency_name": settings.agency_name,
            "error": "",
            "username": "",
            "agency_contact": "" if settings.agency_contact == "contact@example.com" else settings.agency_contact,
            "whatsapp_number": settings.whatsapp_number,
            "setup_csrf": setup_csrf,
            "require_setup_token": settings.has_setup_token,
        },
    )
    create_setup_csrf_cookie(resp, settings, _signing_secret(request), token=setup_csrf)
    return resp


@router.post("/setup")
async def setup_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    agency_contact: str = Form(""),
    whatsapp_number: str = Form(""),
    setup_token: str = Form(""),
    csrf_token: str = Form(""),
):
    if not _needs_initial_setup(request):
        raise HTTPException(status_code=403, detail="Initial setup is already complete.")

    settings = request.app.state.settings
    secret = _signing_secret(request)
    verify_setup_csrf(request, csrf_token, secret, app_base_url=settings.app_base_url)

    clean_username = username.strip()
    clean_contact = agency_contact.strip()
    clean_whatsapp = whatsapp_number.strip()

    if settings.has_setup_token:
        provided = setup_token.strip().encode("utf-8")
        expected = settings.setup_token.strip().encode("utf-8")
        if not provided or not secrets.compare_digest(provided, expected):
            return request.app.state.templates.TemplateResponse(
                request=request,
                name="setup.html",
                context={
                    "agency_name": settings.agency_name,
                    "error": "Invalid setup token.",
                    "username": clean_username,
                    "agency_contact": clean_contact,
                    "whatsapp_number": clean_whatsapp,
                    "setup_csrf": csrf_token,
                    "require_setup_token": True,
                },
                status_code=403,
            )

    error = ""
    if len(clean_username) < 2 or len(clean_username) > 64 or any(ch.isspace() for ch in clean_username):
        error = "Username must be 2 to 64 characters with no spaces."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif len(password.encode("utf-8")) > MAX_PASSWORD_LENGTH:
        error = f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    elif password != confirm_password:
        error = "Passwords do not match."

    if error:
        resp = request.app.state.templates.TemplateResponse(
            request=request,
            name="setup.html",
            context={
                "agency_name": settings.agency_name,
                "error": error,
                "username": clean_username,
                "agency_contact": clean_contact,
                "whatsapp_number": clean_whatsapp,
                "setup_csrf": csrf_token,
                "require_setup_token": settings.has_setup_token,
            },
            status_code=400,
        )
        return resp

    pw_hash = hash_password(password)
    with get_db(settings.database_path) as conn:
        created = create_initial_admin_account(
            conn,
            username=clean_username,
            password_hash=pw_hash,
            agency_contact=clean_contact,
            whatsapp_number=clean_whatsapp,
        )
        session_version = get_session_version(conn)
    if not created:
        raise HTTPException(status_code=403, detail="Initial setup is already complete.")

    resp = RedirectResponse(url="/admin", status_code=303)
    clear_setup_csrf_cookie(resp)
    create_session_cookie(
        resp,
        clean_username,
        settings,
        secret_key=secret,
        session_version=session_version,
        password_fp=credential_fingerprint(secret, pw_hash),
    )
    return resp


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if _needs_initial_setup(request):
        return RedirectResponse(url="/admin/setup", status_code=303)
    settings = request.app.state.settings
    if _require_admin(request):
        return RedirectResponse(url="/admin", status_code=303)
    demo_portal_url = ""
    with get_db(settings.database_path) as conn:
        ws = get_workspace_settings(conn, settings.agency_name, settings.agency_contact)
        if settings.demo_mode:
            active_projects = list_projects(conn, archived=False)
            if active_projects:
                demo_portal_url = _portal_url(request, active_projects[0]["public_token"])
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "agency_name": ws["agency_name"],
            "error": "",
            "username": "",
            "demo_portal_url": demo_portal_url,
        },
    )


@router.post("/demo-login")
async def demo_login_submit(request: Request):
    settings = request.app.state.settings
    if not settings.demo_mode:
        raise HTTPException(status_code=404, detail="Not found.")
    _verify_same_origin(request, app_base_url=settings.app_base_url)

    expected_user, session_version, expected_fp = _active_admin_state(request)
    if not expected_user:
        raise HTTPException(status_code=503, detail="Demo account unavailable.")

    resp = RedirectResponse(url="/admin", status_code=303)
    create_session_cookie(
        resp,
        expected_user,
        settings,
        secret_key=_signing_secret(request),
        session_version=session_version,
        password_fp=expected_fp,
    )
    return resp


@router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    if _needs_initial_setup(request):
        return RedirectResponse(url="/admin/setup", status_code=303)

    settings = request.app.state.settings
    if settings.demo_mode:
        return JSONResponse(
            {"ok": False, "error": "Account changes are disabled in live demo mode."},
            status_code=403,
        )
    clean_username = username.strip()
    client_ip = request.client.host if request.client else "unknown"
    invalid_username = (
        not clean_username
        or len(clean_username) > MAX_USERNAME_LENGTH
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean_username)
    )
    rate_limit_user = "__invalid__" if invalid_username else clean_username
    safe_log_user = clean_username[:MAX_USERNAME_LENGTH]
    display_username = "" if invalid_username else clean_username

    with get_db(settings.database_path) as conn:
        db_account = get_admin_account(conn)
        ws = get_workspace_settings(conn, settings.agency_name, settings.agency_contact)
        retry_after = check_login_rate_limit(conn, client_ip, rate_limit_user)

    if retry_after > 0:
        logger.warning(
            "Rate-limited admin login attempt ip=%r user=%r retry_after=%ds",
            client_ip,
            safe_log_user,
            retry_after,
        )
        resp = request.app.state.templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "agency_name": ws["agency_name"],
                "error": "Too many failed sign-in attempts. Please wait a few minutes and try again.",
                "username": display_username,
            },
            status_code=429,
        )
        resp.headers["Retry-After"] = str(retry_after)
        return resp

    authed_user = (
        None
        if invalid_username
        else verify_credentials(clean_username, password, settings, db_account=db_account)
    )
    if not authed_user:
        with get_db(settings.database_path) as conn:
            record_failed_login(conn, client_ip, rate_limit_user)
        logger.warning(
            "Failed admin login attempt ip=%r user=%r",
            client_ip,
            safe_log_user,
        )
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "agency_name": ws["agency_name"],
                "error": "Invalid username or password.",
                "username": display_username,
            },
            status_code=401,
        )

    secret = _signing_secret(request)
    active_cred = (
        db_account["password_hash"]
        if (db_account and db_account.get("password_hash"))
        else settings.admin_password
    )
    with get_db(settings.database_path) as conn:
        clear_failed_logins(conn, client_ip, rate_limit_user)
        session_version = get_session_version(conn)
    resp = RedirectResponse(url="/admin", status_code=303)
    create_session_cookie(
        resp,
        authed_user,
        settings,
        secret_key=secret,
        session_version=session_version,
        password_fp=credential_fingerprint(secret, active_cred),
    )
    return resp


@router.post("/logout")
async def logout(request: Request, csrf_token: str = Form(default="")):
    session = _require_admin(request)
    if session:
        verify_csrf(request, session, csrf_token)
        if not request.app.state.settings.demo_mode:
            with get_db(request.app.state.settings.database_path) as conn:
                bump_session_version(conn)
    resp = RedirectResponse(url="/admin/login", status_code=303)
    clear_session_cookie(resp)
    return resp


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request, view: str = "active", q: str = "", error: str = "", saved: str = ""
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)

    settings = request.app.state.settings
    show_archived = view == "archived"
    search_query = (q or "").strip()

    with get_db(settings.database_path) as conn:
        ws = get_workspace_settings(
            conn, settings.agency_name, settings.agency_contact, settings.whatsapp_number
        )
        raw_projects = list_projects(conn, archived=show_archived, query=search_query)
        stats = count_projects(conn)
        enriched = []
        for proj in raw_projects:
            ms = list_milestones(conn, proj["id"])
            prog = compute_progress(ms)
            url = _portal_url(request, proj["public_token"])
            expired = is_link_expired(proj["link_expires_at"])
            enriched.append(
                {
                    **proj,
                    "milestones": ms,
                    "progress": prog,
                    "portal_url": url,
                    "link_expired": expired,
                    "link_live": (not proj["archived"]) and bool(proj["link_active"]) and (not expired),
                }
            )

    ctx = {
        "agency_name": ws["agency_name"],
        "agency_contact": ws["agency_contact"],
        "whatsapp_number": ws["whatsapp_number"],
        "admin_username": session["u"],
        "setup_completed": ws["setup_completed"],
        "tour_completed": ws["tour_completed"],
        "csrf_token": session["csrf"],
        "projects": enriched,
        "stats": stats,
        "view": "archived" if show_archived else "active",
        "q": search_query,
        "statuses": PROJECT_STATUSES,
        "error": error,
        "saved": saved,
    }
    if _is_htmx(request):
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="admin/partials/projects_table.html",
            context=ctx,
        )
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context=ctx,
    )


@router.post("/settings")
async def save_settings_route(
    request: Request,
    agency_contact: str = Form(""),
    whatsapp_number: str = Form(""),
    skip: str = Form(""),
    next_url: str = Form("/admin"),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    settings = request.app.state.settings
    with get_db(settings.database_path) as conn:
        if skip.lower() in ("1", "true", "yes"):
            save_workspace_settings(conn, setup_completed=True)
        else:
            save_workspace_settings(
                conn,
                agency_contact=agency_contact.strip(),
                whatsapp_number=whatsapp_number.strip(),
                setup_completed=True,
            )
        ws = get_workspace_settings(
            conn, settings.agency_name, settings.agency_contact, settings.whatsapp_number
        )

    if "application/json" in request.headers.get("Accept", ""):
        return JSONResponse(
            {
                "ok": True,
                "agency_contact": ws["agency_contact"],
                "whatsapp_number": ws["whatsapp_number"],
            }
        )

    safe_next = next_url if next_url.startswith("/admin") else "/admin"
    sep = "&" if "?" in safe_next else "?"
    return RedirectResponse(url=f"{safe_next}{sep}saved=settings", status_code=303)


@router.post("/account")
async def update_account_route(
    request: Request,
    username: str = Form(...),
    current_password: str = Form(...),
    new_password: str = Form(""),
    confirm_password: str = Form(""),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    settings = request.app.state.settings
    if settings.demo_mode:
        return JSONResponse(
            {"ok": False, "error": "Account changes are disabled in live demo mode."},
            status_code=403,
        )
    clean_username = username.strip()

    with get_db(settings.database_path) as conn:
        db_account = get_admin_account(conn)

    if not verify_credentials(session["u"], current_password, settings, db_account=db_account):
        return JSONResponse(
            {"ok": False, "error": "Current password is incorrect."},
            status_code=400,
        )

    if len(clean_username) < 2 or len(clean_username) > 64 or any(ch.isspace() for ch in clean_username):
        return JSONResponse(
            {"ok": False, "error": "Username must be 2 to 64 characters with no spaces."},
            status_code=400,
        )

    if new_password:
        if len(new_password) < 8:
            return JSONResponse(
                {"ok": False, "error": "New password must be at least 8 characters."},
                status_code=400,
            )
        if len(new_password.encode("utf-8")) > MAX_PASSWORD_LENGTH:
            return JSONResponse(
                {"ok": False, "error": f"New password must be at most {MAX_PASSWORD_LENGTH} characters."},
                status_code=400,
            )
        if new_password != confirm_password:
            return JSONResponse(
                {"ok": False, "error": "New passwords do not match."},
                status_code=400,
            )
        next_hash = hash_password(new_password)
    elif db_account and db_account.get("password_hash"):
        next_hash = db_account["password_hash"]
    else:
        next_hash = hash_password(current_password)

    with get_db(settings.database_path) as conn:
        new_session_version = update_admin_account(conn, clean_username, next_hash)

    secret = _signing_secret(request)
    resp = JSONResponse({"ok": True, "username": clean_username})
    create_session_cookie(
        resp,
        clean_username,
        settings,
        secret_key=secret,
        csrf_token=session["csrf"],
        session_version=new_session_version,
        password_fp=credential_fingerprint(secret, next_hash),
    )
    return resp


@router.post("/tour/complete")
async def complete_tour_route(
    request: Request,
    scope: str = Form("dashboard"),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if scope == "project":
            save_workspace_settings(conn, project_tour_completed=True)
        else:
            save_workspace_settings(conn, tour_completed=True)
    return JSONResponse({"ok": True})


@router.post("/projects")
async def create_project_route(
    request: Request,
    client_name: str = Form(...),
    title: str = Form(...),
    status: str = Form("in_progress"),
    est_delivery: str = Form(""),
    summary: str = Form(""),
    add_default_steps: str = Form(""),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    settings = request.app.state.settings
    try:
        with get_db(settings.database_path) as conn:
            if settings.demo_mode and count_projects(conn)["total"] >= DEMO_MAX_PROJECTS:
                raise ValueError(f"Demo mode is limited to {DEMO_MAX_PROJECTS} projects.")
            project = create_project(
                conn,
                client_name=client_name,
                title=title,
                status=status,
                est_delivery=est_delivery,
                summary=summary,
            )
            if add_default_steps.lower() in ("1", "true", "on", "yes"):
                for step_title, step_desc, step_status in DEFAULT_STARTER_STEPS:
                    add_milestone(conn, project["id"], step_title, step_desc, step_status)
    except ValueError as exc:
        return RedirectResponse(url=f"/admin?error={exc}", status_code=303)

    return RedirectResponse(url=f"/admin/projects/{project['id']}", status_code=303)


@router.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(request: Request, project_id: int, saved: str = ""):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)

    settings = request.app.state.settings
    with get_db(settings.database_path) as conn:
        ws = get_workspace_settings(
            conn, settings.agency_name, settings.agency_contact, settings.whatsapp_number
        )
        project = get_project(conn, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        milestones = list_milestones(conn, project_id)
        updates = list_updates(conn, project_id)
        deliverables = list_deliverables(conn, project_id)

    progress = compute_progress(milestones)
    magic_ctx = _magic_link_context(request, project, milestones, session["csrf"])

    return request.app.state.templates.TemplateResponse(
        request=request,
        name="admin/project_detail.html",
        context={
            "agency_name": ws["agency_name"],
            "agency_contact": ws["agency_contact"],
            "whatsapp_number": ws["whatsapp_number"],
            "admin_username": session["u"],
            "setup_completed": ws["setup_completed"],
            "tour_completed": ws["tour_completed"],
            "project_tour_completed": ws["project_tour_completed"],
            "csrf_token": session["csrf"],
            "project": project,
            "milestones": milestones,
            "progress": progress,
            "updates": updates,
            "deliverables": deliverables,
            "statuses": PROJECT_STATUSES,
            "saved": saved,
            **magic_ctx,
        },
    )


@router.post("/projects/{project_id}/edit")
async def edit_project_route(
    request: Request,
    project_id: int,
    client_name: str = Form(...),
    title: str = Form(...),
    status: str = Form("in_progress"),
    est_delivery: str = Form(""),
    summary: str = Form(""),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    settings = request.app.state.settings
    with get_db(settings.database_path) as conn:
        if not get_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            update_project(
                conn,
                project_id=project_id,
                client_name=client_name,
                title=title,
                status=status,
                est_delivery=est_delivery,
                summary=summary,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    return RedirectResponse(url=f"/admin/projects/{project_id}?saved=1", status_code=303)


@router.post("/projects/{project_id}/archive")
async def archive_project_route(
    request: Request, project_id: int, csrf_token: str = Form("")
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if not archive_project(conn, project_id, archived=True):
            raise HTTPException(status_code=404, detail="Project not found.")
    return RedirectResponse(url=f"/admin/projects/{project_id}?saved=archived", status_code=303)


@router.post("/projects/{project_id}/unarchive")
async def unarchive_project_route(
    request: Request, project_id: int, csrf_token: str = Form("")
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if not archive_project(conn, project_id, archived=False):
            raise HTTPException(status_code=404, detail="Project not found.")
    return RedirectResponse(url=f"/admin/projects/{project_id}?saved=unarchived", status_code=303)


@router.post("/projects/{project_id}/delete")
async def delete_project_route(
    request: Request, project_id: int, csrf_token: str = Form("")
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if not delete_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
    return RedirectResponse(url="/admin", status_code=303)


def _render_magic_panel_response(
    request: Request, project: dict, milestones: list[dict], csrf_token: str, flash: str
):
    if _is_htmx(request):
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="admin/partials/magic_link_panel.html",
            context=_magic_link_context(request, project, milestones, csrf_token, flash=flash),
        )
    return RedirectResponse(url=f"/admin/projects/{project['id']}", status_code=303)


@router.post("/projects/{project_id}/token/rotate")
async def rotate_token_route(
    request: Request, project_id: int, csrf_token: str = Form("")
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        project = rotate_project_token(conn, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        milestones = list_milestones(conn, project_id)

    return _render_magic_panel_response(
        request, project, milestones, session["csrf"], "New client link generated. Previous link is inactive"
    )


@router.post("/projects/{project_id}/token/toggle")
async def toggle_link_route(
    request: Request, project_id: int, csrf_token: str = Form("")
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        existing = get_project(conn, project_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Project not found.")
        next_active = not bool(existing["link_active"])
        project = set_project_link_active(conn, project_id, next_active)
        milestones = list_milestones(conn, project_id)

    msg = "Client link re-enabled" if next_active else "Client link paused"
    return _render_magic_panel_response(request, project, milestones, session["csrf"], msg)


@router.post("/projects/{project_id}/token/expiry")
async def update_expiry_route(
    request: Request,
    project_id: int,
    link_expires_at: str = Form(""),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if not get_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            project = update_project_expiry(conn, project_id, link_expires_at)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid expiry date format (use YYYY-MM-DD).")
        milestones = list_milestones(conn, project_id)

    msg = f"Expiry set to {project['link_expires_at']}" if project["link_expires_at"] else "Link expiry cleared"
    return _render_magic_panel_response(request, project, milestones, session["csrf"], msg)


def _render_milestones_response(
    request: Request,
    project_id: int,
    csrf_token: str,
    error: str = "",
    deleted_milestone: dict | None = None,
):
    with get_db(request.app.state.settings.database_path) as conn:
        project = get_project(conn, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        milestones = list_milestones(conn, project_id)

    if _is_htmx(request):
        progress = compute_progress(milestones)
        magic_ctx = _magic_link_context(request, project, milestones, csrf_token)
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="admin/partials/milestones_list.html",
            context={
                "project": project,
                "milestones": milestones,
                "progress": progress,
                "csrf_token": csrf_token,
                "milestone_error": error,
                "deleted_milestone": deleted_milestone,
                "oob_magic_panel": True,
                **magic_ctx,
            },
        )
    return RedirectResponse(url=f"/admin/projects/{project_id}", status_code=303)


@router.post("/projects/{project_id}/milestones")
async def add_milestone_route(
    request: Request,
    project_id: int,
    title: str = Form(...),
    description: str = Form(""),
    status: str = Form("pending"),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    error = ""
    with get_db(request.app.state.settings.database_path) as conn:
        if not get_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            add_milestone(conn, project_id, title=title, description=description, status=status)
        except ValueError as exc:
            error = str(exc)

    return _render_milestones_response(request, project_id, session["csrf"], error=error)


@router.post("/projects/{project_id}/milestones/{milestone_id}/status")
async def update_milestone_status_route(
    request: Request,
    project_id: int,
    milestone_id: int,
    status: str = Form(...),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        if not set_milestone_status(conn, project_id, milestone_id, status):
            raise HTTPException(status_code=404, detail="Milestone not found.")

    return _render_milestones_response(request, project_id, session["csrf"])


@router.post("/projects/{project_id}/milestones/{milestone_id}/move")
async def move_milestone_route(
    request: Request,
    project_id: int,
    milestone_id: int,
    direction: str = Form(...),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    if direction not in ("up", "down"):
        raise HTTPException(status_code=400, detail="Direction must be 'up' or 'down'.")

    with get_db(request.app.state.settings.database_path) as conn:
        move_milestone(conn, project_id, milestone_id, direction)

    return _render_milestones_response(request, project_id, session["csrf"])


@router.post("/projects/{project_id}/milestones/{milestone_id}/delete")
async def delete_milestone_route(
    request: Request,
    project_id: int,
    milestone_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        deleted = delete_milestone(conn, project_id, milestone_id)

    return _render_milestones_response(
        request, project_id, session["csrf"], deleted_milestone=deleted
    )


@router.post("/projects/{project_id}/milestones/{milestone_id}/restore")
async def restore_milestone_route(
    request: Request,
    project_id: int,
    milestone_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        restore_milestone(conn, project_id, milestone_id)

    return _render_milestones_response(request, project_id, session["csrf"])


def _render_updates_response(
    request: Request,
    project_id: int,
    csrf_token: str,
    error: str = "",
    deleted_update: dict | None = None,
):
    with get_db(request.app.state.settings.database_path) as conn:
        project = get_project(conn, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        updates = list_updates(conn, project_id)

    if _is_htmx(request):
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="admin/partials/updates_list.html",
            context={
                "project": project,
                "updates": updates,
                "csrf_token": csrf_token,
                "update_error": error,
                "deleted_update": deleted_update,
            },
        )
    return RedirectResponse(url=f"/admin/projects/{project_id}", status_code=303)


@router.post("/projects/{project_id}/updates")
async def add_update_route(
    request: Request,
    project_id: int,
    body: str = Form(...),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    error = ""
    with get_db(request.app.state.settings.database_path) as conn:
        if not get_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            add_update(conn, project_id, body=body)
        except ValueError as exc:
            error = str(exc)

    return _render_updates_response(request, project_id, session["csrf"], error=error)


@router.post("/projects/{project_id}/updates/{update_id}/delete")
async def delete_update_route(
    request: Request,
    project_id: int,
    update_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        deleted = delete_update(conn, project_id, update_id)

    return _render_updates_response(request, project_id, session["csrf"], deleted_update=deleted)


@router.post("/projects/{project_id}/updates/{update_id}/restore")
async def restore_update_route(
    request: Request,
    project_id: int,
    update_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        restore_update(conn, project_id, update_id)

    return _render_updates_response(request, project_id, session["csrf"])


def _render_deliverables_response(
    request: Request, project_id: int, csrf_token: str, error: str = ""
):
    with get_db(request.app.state.settings.database_path) as conn:
        project = get_project(conn, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        deliverables = list_deliverables(conn, project_id)

    if _is_htmx(request):
        return request.app.state.templates.TemplateResponse(
            request=request,
            name="admin/partials/deliverables_list.html",
            context={
                "project": project,
                "deliverables": deliverables,
                "csrf_token": csrf_token,
                "deliverable_error": error,
            },
        )
    return RedirectResponse(url=f"/admin/projects/{project_id}", status_code=303)


@router.post("/projects/{project_id}/deliverables")
async def add_deliverable_route(
    request: Request,
    project_id: int,
    label: str = Form(...),
    url: str = Form(...),
    status: str = Form("draft"),
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    error = ""
    with get_db(request.app.state.settings.database_path) as conn:
        if not get_project(conn, project_id):
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            add_deliverable(conn, project_id, label=label, url=url, status=status)
        except ValueError as exc:
            error = str(exc)

    return _render_deliverables_response(request, project_id, session["csrf"], error=error)


@router.post("/projects/{project_id}/deliverables/{deliverable_id}/toggle")
async def toggle_deliverable_route(
    request: Request,
    project_id: int,
    deliverable_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        toggle_deliverable_status(conn, project_id, deliverable_id)

    return _render_deliverables_response(request, project_id, session["csrf"])


@router.post("/projects/{project_id}/deliverables/{deliverable_id}/delete")
async def delete_deliverable_route(
    request: Request,
    project_id: int,
    deliverable_id: int,
    csrf_token: str = Form(""),
):
    session = _require_admin(request)
    if not session:
        return _unauthorized_response(request)
    verify_csrf(request, session, csrf_token)

    with get_db(request.app.state.settings.database_path) as conn:
        delete_deliverable(conn, project_id, deliverable_id)

    return _render_deliverables_response(request, project_id, session["csrf"])
