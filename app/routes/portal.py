from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.database import (
    get_db,
    get_project_by_token,
    get_workspace_settings,
    list_deliverables,
    list_milestones,
    list_updates,
)
from app.models import compute_progress, format_whatsapp_url, is_link_expired

router = APIRouter()

PORTAL_SECURITY_HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "Cache-Control": "no-store, private",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "style-src 'self'; "
        "script-src 'none'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'none'"
    ),
}


def _apply_portal_headers(response: HTMLResponse) -> HTMLResponse:
    for header, value in PORTAL_SECURITY_HEADERS.items():
        response.headers[header] = value
    return response


@router.get("/p/{token}", response_class=HTMLResponse)
async def public_client_portal(request: Request, token: str):
    settings = request.app.state.settings
    templates = request.app.state.templates

    with get_db(settings.database_path) as conn:
        ws = get_workspace_settings(
            conn, settings.agency_name, settings.agency_contact, settings.whatsapp_number
        )
        whatsapp_url = format_whatsapp_url(str(ws["whatsapp_number"]))
        project = get_project_by_token(conn, token)

        if project is None:
            resp = templates.TemplateResponse(
                request=request,
                name="portal/inactive.html",
                context={
                    "agency_name": ws["agency_name"],
                    "agency_contact": ws["agency_contact"],
                    "whatsapp_number": ws["whatsapp_number"],
                    "whatsapp_url": whatsapp_url,
                },
                status_code=404,
            )
            return _apply_portal_headers(resp)

        is_inactive = (
            bool(project["archived"])
            or not bool(project["link_active"])
            or is_link_expired(project["link_expires_at"])
        )
        if is_inactive:
            resp = templates.TemplateResponse(
                request=request,
                name="portal/inactive.html",
                context={
                    "agency_name": ws["agency_name"],
                    "agency_contact": ws["agency_contact"],
                    "whatsapp_number": ws["whatsapp_number"],
                    "whatsapp_url": whatsapp_url,
                },
                status_code=410,
            )
            return _apply_portal_headers(resp)

        milestones = list_milestones(conn, project["id"])
        updates = list_updates(conn, project["id"])
        deliverables = list_deliverables(conn, project["id"])

    progress = compute_progress(milestones)

    resp = templates.TemplateResponse(
        request=request,
        name="portal/view.html",
        context={
            "agency_name": ws["agency_name"],
            "agency_contact": ws["agency_contact"],
            "whatsapp_number": ws["whatsapp_number"],
            "whatsapp_url": whatsapp_url,
            "project": project,
            "milestones": milestones,
            "progress": progress,
            "updates": updates,
            "deliverables": deliverables,
        },
        status_code=200,
    )
    return _apply_portal_headers(resp)
