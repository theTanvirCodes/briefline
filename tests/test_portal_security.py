from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.database import get_db, get_project
from app.main import create_app


def _make_project(client: TestClient, csrf: str) -> int:
    resp = client.post(
        "/admin/projects",
        data={
            "client_name": "Northstar Coffee",
            "title": "Storefront Redesign",
            "status": "in_review",
            "est_delivery": "Thursday",
            "summary": "Clean redesign.",
            "add_default_steps": "true",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    return int(re.match(r"^/admin/projects/(\d+)$", resp.headers["location"]).group(1))


def test_public_portal_accessible_without_login_and_sets_security_headers(
    auth_client, test_settings
):
    admin_client, csrf = auth_client
    pid = _make_project(admin_client, csrf)

    with get_db(test_settings.database_path) as conn:
        proj = get_project(conn, pid)
        token = proj["public_token"]
        assert len(token) >= 32

    # Separate anonymous client (logged out / incognito)
    anon_app = create_app(test_settings)
    with TestClient(anon_app) as anon:
        resp = anon.get(f"/p/{token}")
        assert resp.status_code == 200
        assert "Storefront Redesign" in resp.text
        assert "Northstar Coffee" in resp.text
        assert "Step 2 of 5" in resp.text

        # Security headers
        assert resp.headers.get("referrer-policy") == "no-referrer"
        assert resp.headers.get("x-robots-tag") == "noindex, nofollow"
        assert "no-store" in (resp.headers.get("cache-control") or "")
        assert resp.headers.get("x-frame-options") == "DENY"
        assert "script-src 'none'" in (resp.headers.get("content-security-policy") or "")

        # Zero script tags and zero inline styles on public client page (strict CSP)
        assert "<script" not in resp.text.lower()
        assert 'style="' not in resp.text.lower()


def test_unknown_token_returns_404_with_friendly_page_and_security_headers(client: TestClient):
    resp = client.get("/p/does-not-exist-random-token")
    assert resp.status_code == 404
    assert "This project link is no longer active" in resp.text
    assert "Test Studio" in resp.text
    assert resp.headers.get("referrer-policy") == "no-referrer"
    assert resp.headers.get("x-robots-tag") == "noindex, nofollow"


def test_token_rotation_immediately_invalidates_old_link(auth_client, test_settings):
    admin_client, csrf = auth_client
    pid = _make_project(admin_client, csrf)

    with get_db(test_settings.database_path) as conn:
        old_token = get_project(conn, pid)["public_token"]

    rot = admin_client.post(
        f"/admin/projects/{pid}/token/rotate",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert rot.status_code == 200

    with get_db(test_settings.database_path) as conn:
        new_token = get_project(conn, pid)["public_token"]

    assert new_token != old_token

    anon_app = create_app(test_settings)
    with TestClient(anon_app) as anon:
        old_resp = anon.get(f"/p/{old_token}")
        assert old_resp.status_code == 404
        assert "This project link is no longer active" in old_resp.text
        assert "Storefront Redesign" not in old_resp.text
        assert "Northstar Coffee" not in old_resp.text
        assert old_token not in old_resp.text
        assert f"/projects/{pid}" not in old_resp.text

        new_resp = anon.get(f"/p/{new_token}")
        assert new_resp.status_code == 200
        assert "Storefront Redesign" in new_resp.text


def test_revoke_expiry_and_archive_disable_public_link(auth_client, test_settings):
    admin_client, csrf = auth_client
    pid = _make_project(admin_client, csrf)

    with get_db(test_settings.database_path) as conn:
        token = get_project(conn, pid)["public_token"]

    anon_app = create_app(test_settings)
    with TestClient(anon_app) as anon:
        assert anon.get(f"/p/{token}").status_code == 200

        # 1. Pause / Revoke
        admin_client.post(
            f"/admin/projects/{pid}/token/toggle",
            headers={"HX-Request": "true", "X-CSRF-Token": csrf},
        )
        revoked = anon.get(f"/p/{token}")
        assert revoked.status_code == 410
        assert "This project link is no longer active" in revoked.text
        assert "Storefront Redesign" not in revoked.text
        assert "Northstar Coffee" not in revoked.text

        # Re-enable link
        admin_client.post(
            f"/admin/projects/{pid}/token/toggle",
            headers={"HX-Request": "true", "X-CSRF-Token": csrf},
        )
        assert anon.get(f"/p/{token}").status_code == 200

        # 2. Past Expiry Date
        admin_client.post(
            f"/admin/projects/{pid}/token/expiry",
            data={"link_expires_at": "2020-01-01"},
            headers={"HX-Request": "true", "X-CSRF-Token": csrf},
        )
        expired = anon.get(f"/p/{token}")
        assert expired.status_code == 410
        assert "Storefront Redesign" not in expired.text

        # Clear expiry -> live again
        admin_client.post(
            f"/admin/projects/{pid}/token/expiry",
            data={"link_expires_at": ""},
            headers={"HX-Request": "true", "X-CSRF-Token": csrf},
        )
        assert anon.get(f"/p/{token}").status_code == 200

        # 3. Archive project -> automatically disables public link
        admin_client.post(
            f"/admin/projects/{pid}/archive",
            data={"csrf_token": csrf},
            follow_redirects=False,
        )
        archived_resp = anon.get(f"/p/{token}")
        assert archived_resp.status_code == 410
        assert "Storefront Redesign" not in archived_resp.text
        assert "This project link is no longer active" in archived_resp.text


def test_seed_demo_is_idempotent(tmp_path):
    from app.config import Settings
    from app.database import list_projects

    cfg = Settings(
        agency_name="Demo Studio",
        agency_contact="hello@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="secret",
        secret_key="secret-key",
        app_base_url="http://testserver",
        database_path=str(tmp_path / "seed_test.db"),
        cookie_secure=False,
        seed_demo=True,
        session_max_age=3600,
    )
    app1 = create_app(cfg)
    with TestClient(app1):
        pass
    with get_db(cfg.database_path) as conn:
        first_count = len(list_projects(conn, archived=False))
        assert first_count == 2

    # Second startup must NOT duplicate demo projects
    app2 = create_app(cfg)
    with TestClient(app2):
        pass
    with get_db(cfg.database_path) as conn:
        second_count = len(list_projects(conn, archived=False))
        assert second_count == first_count


def test_whatsapp_snippet_is_concise_and_human():
    from app.models import build_whatsapp_snippet

    snippet = build_whatsapp_snippet(
        {"client_name": "Harborline Roasters", "title": "Wholesale Catalog", "status": "in_review"},
        [
            {"title": "Scope", "status": "completed"},
            {"title": "Staging review", "status": "in_progress"},
        ],
        "https://status.example.com/p/abc",
    )
    assert snippet == (
        "Hi Harborline Roasters, update on Wholesale Catalog: "
        "currently on Step 2 of 2: Staging review. Live link: https://status.example.com/p/abc"
    )
    assert "—" not in snippet


def test_wal_online_backup_captures_latest_committed_data(auth_client, test_settings, tmp_path):
    import sqlite3

    client, csrf = auth_client
    pid = _make_project(client, csrf)

    backup_path = tmp_path / "portal-backup.db"
    src = sqlite3.connect(test_settings.database_path)
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    # Open standalone backup copy (no -wal/-shm sidecars) and verify latest project exists
    check = sqlite3.connect(str(backup_path))
    try:
        row = check.execute("SELECT title FROM projects WHERE id = ?", (pid,)).fetchone()
        assert row is not None
        assert row[0] == "Storefront Redesign"
    finally:
        check.close()


def test_corrupt_expiry_fails_closed_and_deliverable_domain_matching_is_strict():
    from app.models import infer_deliverable_category, is_link_expired

    assert is_link_expired("not-a-valid-date") is True
    assert infer_deliverable_category("https://www.figma.com/file/abc") == "Figma"
    assert infer_deliverable_category("https://figma.com.evil.example/file/abc") == "External Link"

