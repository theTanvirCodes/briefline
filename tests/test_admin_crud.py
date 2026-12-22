from __future__ import annotations

import re

from app.database import get_db, get_project, list_deliverables, list_milestones, list_updates


def _create_project(client, csrf: str, client_name="Acme Co", title="Storefront Launch", default_steps="true") -> int:
    resp = client.post(
        "/admin/projects",
        data={
            "client_name": client_name,
            "title": title,
            "status": "in_progress",
            "est_delivery": "Friday, Dec 25",
            "summary": "Launching the new web storefront.",
            "add_default_steps": default_steps,
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    m = re.match(r"^/admin/projects/(\d+)$", resp.headers["location"])
    assert m
    return int(m.group(1))


def test_project_and_milestone_crud(auth_client, test_settings):
    client, csrf = auth_client
    pid = _create_project(client, csrf, default_steps="")

    # Edit project metadata
    edit_resp = client.post(
        f"/admin/projects/{pid}/edit",
        data={
            "client_name": "Acme Retail",
            "title": "Storefront v2",
            "status": "in_review",
            "est_delivery": "Monday, Dec 28",
            "summary": "Updated scope summary.",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert edit_resp.status_code == 303

    # Add two milestones via HTMX
    m1_resp = client.post(
        f"/admin/projects/{pid}/milestones",
        data={"title": "Discovery", "description": "Kickoff call", "status": "completed"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert m1_resp.status_code == 200
    assert "Discovery" in m1_resp.text

    m2_resp = client.post(
        f"/admin/projects/{pid}/milestones",
        data={"title": "Design Review", "description": "Figma walkthrough", "status": "in_progress"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert m2_resp.status_code == 200
    assert "Step 2 of 2: Design Review" in m2_resp.text

    with get_db(test_settings.database_path) as conn:
        milestones = list_milestones(conn, pid)
        assert len(milestones) == 2
        m1_id, m2_id = milestones[0]["id"], milestones[1]["id"]

    # Move second milestone up
    move_resp = client.post(
        f"/admin/projects/{pid}/milestones/{m2_id}/move",
        data={"direction": "up"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert move_resp.status_code == 200

    with get_db(test_settings.database_path) as conn:
        reordered = list_milestones(conn, pid)
        assert [m["id"] for m in reordered] == [m2_id, m1_id]

    # Mark milestone completed
    status_resp = client.post(
        f"/admin/projects/{pid}/milestones/{m2_id}/status",
        data={"status": "completed"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert status_resp.status_code == 200
    assert "All 2 of 2 steps completed" in status_resp.text

    # Delete milestone -> soft-deleted with Undo banner, then restore
    del_resp = client.post(
        f"/admin/projects/{pid}/milestones/{m1_id}/delete",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert del_resp.status_code == 200
    assert "Undo" in del_resp.text
    with get_db(test_settings.database_path) as conn:
        assert len(list_milestones(conn, pid)) == 1

    restore_resp = client.post(
        f"/admin/projects/{pid}/milestones/{m1_id}/restore",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert restore_resp.status_code == 200
    with get_db(test_settings.database_path) as conn:
        assert len(list_milestones(conn, pid)) == 2


def test_project_search_and_update_undo(auth_client, test_settings):
    client, csrf = auth_client
    p1 = _create_project(client, csrf, client_name="Harborline Roasters", title="Wholesale Catalog", default_steps="")
    _create_project(client, csrf, client_name="Oakwood Dental", title="Booking Form", default_steps="")

    # Search by client name via HTMX
    res = client.get("/admin?view=active&q=oakwood", headers={"HX-Request": "true"})
    assert res.status_code == 200
    assert "Booking Form" in res.text
    assert "Wholesale Catalog" not in res.text

    # Search with no match
    empty = client.get("/admin?view=active&q=nonexistent", headers={"HX-Request": "true"})
    assert empty.status_code == 200
    assert "Clear search" in empty.text

    # Update delete + Undo restore
    client.post(
        f"/admin/projects/{p1}/updates",
        data={"body": "Initial staging upload."},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    with get_db(test_settings.database_path) as conn:
        uid = list_updates(conn, p1)[0]["id"]

    del_u = client.post(
        f"/admin/projects/{p1}/updates/{uid}/delete",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert del_u.status_code == 200
    assert "Undo" in del_u.text
    with get_db(test_settings.database_path) as conn:
        assert len(list_updates(conn, p1)) == 0

    rest_u = client.post(
        f"/admin/projects/{p1}/updates/{uid}/restore",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert rest_u.status_code == 200
    assert "Initial staging upload." in rest_u.text
    with get_db(test_settings.database_path) as conn:
        assert len(list_updates(conn, p1)) == 1


def test_updates_and_deliverables_validation(auth_client, test_settings):
    client, csrf = auth_client
    pid = _create_project(client, csrf, default_steps="")

    # Post update
    upd = client.post(
        f"/admin/projects/{pid}/updates",
        data={"body": "Finished responsive homepage header."},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert upd.status_code == 200
    assert "Finished responsive homepage header." in upd.text

    # Reject javascript: URL deliverable (XSS protection)
    bad_deliv = client.post(
        f"/admin/projects/{pid}/deliverables",
        data={"label": "Bad Link", "url": "javascript:alert(1)", "status": "draft"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert bad_deliv.status_code == 200
    assert "http://" in bad_deliv.text

    # Reject deliverable URLs with embedded credentials, control chars, or excessive length
    cred_deliv = client.post(
        f"/admin/projects/{pid}/deliverables",
        data={"label": "Spoofed Link", "url": "https://trusted.example@attacker.example/doc", "status": "draft"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert cred_deliv.status_code == 200
    assert "embedded credentials" in cred_deliv.text

    ctrl_deliv = client.post(
        f"/admin/projects/{pid}/deliverables",
        data={"label": "Ctrl Link", "url": "https://example.com/a\nb", "status": "draft"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert ctrl_deliv.status_code == 200
    assert "control characters" in ctrl_deliv.text

    long_deliv = client.post(
        f"/admin/projects/{pid}/deliverables",
        data={"label": "Long Link", "url": "https://example.com/" + ("a" * 2100), "status": "draft"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert long_deliv.status_code == 200
    assert "at most 2048" in long_deliv.text

    # Accept valid HTTPS deliverable
    good_deliv = client.post(
        f"/admin/projects/{pid}/deliverables",
        data={
            "label": "Figma Mockup",
            "url": "https://www.figma.com/file/demo-abc",
            "status": "draft",
        },
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert good_deliv.status_code == 200
    assert "Figma Mockup" in good_deliv.text
    assert "Figma" in good_deliv.text

    with get_db(test_settings.database_path) as conn:
        deliverables = list_deliverables(conn, pid)
        assert len(deliverables) == 1
        assert deliverables[0]["status"] == "draft"
        did = deliverables[0]["id"]
        updates = list_updates(conn, pid)
        assert len(updates) == 1

    # Toggle draft -> final
    tog = client.post(
        f"/admin/projects/{pid}/deliverables/{did}/toggle",
        headers={"HX-Request": "true", "X-CSRF-Token": csrf},
    )
    assert tog.status_code == 200
    with get_db(test_settings.database_path) as conn:
        assert list_deliverables(conn, pid)[0]["status"] == "final"


def test_delete_project(auth_client, test_settings):
    client, csrf = auth_client
    pid = _create_project(client, csrf)
    resp = client.post(
        f"/admin/projects/{pid}/delete",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    with get_db(test_settings.database_path) as conn:
        assert get_project(conn, pid) is None


def test_workspace_settings_and_tour_lifecycle(auth_client, test_settings):
    client, csrf = auth_client
    pid = _create_project(client, csrf, default_steps="")

    # Before setup, dashboard renders first-time setup modal (contact email + WhatsApp, no studio name override)
    dash0 = client.get("/admin")
    assert 'id="setup-modal"' in dash0.text
    assert 'data-setup-done="0"' in dash0.text
    assert 'name="agency_name"' not in dash0.text

    # Save contact email and optional WhatsApp number via JSON
    save_resp = client.post(
        "/admin/settings",
        data={
            "agency_contact": "hello@studio.example",
            "whatsapp_number": "+880 1711-000000",
            "csrf_token": csrf,
        },
        headers={"Accept": "application/json", "X-CSRF-Token": csrf},
    )
    assert save_resp.status_code == 200
    payload = save_resp.json()
    assert payload["ok"] is True
    assert payload["agency_contact"] == "hello@studio.example"
    assert payload["whatsapp_number"] == "+880 1711-000000"

    # Setup modal no longer renders; client portal reflects updated email & WhatsApp link live
    dash1 = client.get("/admin")
    assert 'id="setup-modal"' not in dash1.text
    assert 'data-setup-done="1"' in dash1.text

    with get_db(test_settings.database_path) as conn:
        token = get_project(conn, pid)["public_token"]

    portal_resp = client.get(f"/p/{token}")
    assert portal_resp.status_code == 200
    assert "hello@studio.example" in portal_resp.text
    assert "https://wa.me/8801711000000" in portal_resp.text

    # Complete dashboard walkthrough tour
    tour_resp = client.post(
        "/admin/tour/complete",
        data={"scope": "dashboard", "csrf_token": csrf},
        headers={"X-CSRF-Token": csrf},
    )
    assert tour_resp.status_code == 200
    dash2 = client.get("/admin")
    assert 'data-tour-done="1"' in dash2.text

    # Project detail page has its own independent walkthrough state
    proj1 = client.get(f"/admin/projects/{pid}")
    assert 'data-page="project"' in proj1.text
    assert 'data-tour-done="0"' in proj1.text

    proj_tour_resp = client.post(
        "/admin/tour/complete",
        data={"scope": "project", "csrf_token": csrf},
        headers={"X-CSRF-Token": csrf},
    )
    assert proj_tour_resp.status_code == 200
    proj2 = client.get(f"/admin/projects/{pid}")
    assert 'data-tour-done="1"' in proj2.text

