from __future__ import annotations

from fastapi.testclient import TestClient

from app.auth import SESSION_COOKIE_NAME
from app.config import Settings


def test_unauthenticated_admin_redirects_to_login(client: TestClient):
    resp = client.get("/admin", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"


def test_invalid_login_rejected(client: TestClient):
    resp = client.post(
        "/admin/login",
        data={"username": "admin", "password": "wrong-password"},
        follow_redirects=False,
    )
    assert resp.status_code == 401
    assert "Invalid username or password" in resp.text
    assert SESSION_COOKIE_NAME not in resp.cookies


def test_valid_login_sets_httponly_cookie_and_allows_dashboard(
    client: TestClient, test_settings: Settings
):
    resp = client.post(
        "/admin/login",
        data={
            "username": test_settings.admin_username,
            "password": test_settings.admin_password,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"
    set_cookie = resp.headers.get("set-cookie", "").lower()
    assert SESSION_COOKIE_NAME in set_cookie
    assert "httponly" in set_cookie

    dash = client.get("/admin")
    assert dash.status_code == 200
    assert ">Projects</h1>" in dash.text


def test_login_page_has_no_credential_hints(client: TestClient, test_settings: Settings):
    resp = client.get("/admin/login")
    assert resp.status_code == 200
    assert 'placeholder="Username"' in resp.text
    assert 'placeholder="Password"' in resp.text
    assert 'placeholder="admin"' not in resp.text
    assert test_settings.admin_password not in resp.text


def test_post_without_csrf_is_blocked(auth_client):
    client, _csrf = auth_client
    resp = client.post(
        "/admin/projects",
        data={"client_name": "Acme", "title": "Site"},
        follow_redirects=False,
    )
    assert resp.status_code == 403


def test_logout_clears_session(auth_client):
    client, csrf = auth_client
    resp = client.post(
        "/admin/logout",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"

    after = client.get("/admin", follow_redirects=False)
    assert after.status_code == 303
    assert after.headers["location"] == "/admin/login"


def test_first_run_setup_creates_hashed_admin_and_locks_permanently(tmp_path):
    from app.main import create_app

    fresh_settings = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="",
        secret_key="",
        app_base_url="http://testserver",
        database_path=str(tmp_path / "fresh_setup.db"),
        cookie_secure=False,
        seed_demo=True,
        session_max_age=3600,
    )
    app = create_app(fresh_settings)
    with TestClient(app) as tc:
        # Unconfigured instance redirects /admin and /admin/login to /admin/setup
        r1 = tc.get("/admin", follow_redirects=False)
        assert r1.status_code == 303
        assert r1.headers["location"] == "/admin/setup"

        r2 = tc.get("/admin/login", follow_redirects=False)
        assert r2.status_code == 303
        assert r2.headers["location"] == "/admin/setup"

        # Setup page renders without credential hints and sets signed HttpOnly setup CSRF cookie
        setup_page = tc.get("/admin/setup")
        assert setup_page.status_code == 200
        assert "Create admin account" in setup_page.text
        import re

        m_csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', setup_page.text)
        assert m_csrf, "Missing hidden setup CSRF token"
        setup_csrf = m_csrf.group(1)

        # Missing CSRF token is blocked
        no_csrf = tc.post(
            "/admin/setup",
            data={
                "username": "tanvir",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
            },
            follow_redirects=False,
        )
        assert no_csrf.status_code == 403

        # Cross-origin POST is blocked even with a valid token
        bad_origin = tc.post(
            "/admin/setup",
            data={
                "username": "tanvir",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "https://evil.example"},
            follow_redirects=False,
        )
        assert bad_origin.status_code == 403

        # Reject short password or mismatch
        bad = tc.post(
            "/admin/setup",
            data={
                "username": "tanvir",
                "password": "short",
                "confirm_password": "short",
                "csrf_token": setup_csrf,
            },
            follow_redirects=False,
        )
        assert bad.status_code == 400
        assert "at least 8 characters" in bad.text

        mismatch = tc.post(
            "/admin/setup",
            data={
                "username": "tanvir",
                "password": "strong-password-99",
                "confirm_password": "different-password",
                "csrf_token": setup_csrf,
            },
            follow_redirects=False,
        )
        assert mismatch.status_code == 400
        assert "do not match" in mismatch.text

        # Complete setup -> logs straight in, sets HttpOnly cookie, saves contact + WhatsApp
        ok = tc.post(
            "/admin/setup",
            data={
                "username": "tanvir",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "agency_contact": "hello@tanvir.dev",
                "whatsapp_number": "+880 1711-223344",
                "csrf_token": setup_csrf,
            },
            follow_redirects=False,
        )
        assert ok.status_code == 303
        assert ok.headers["location"] == "/admin"
        assert SESSION_COOKIE_NAME in ok.headers.get("set-cookie", "").lower()

        dash = tc.get("/admin")
        assert dash.status_code == 200
        assert 'data-setup-done="1"' in dash.text
        assert 'id="setup-modal"' not in dash.text

        # Setup endpoint is now permanently locked
        locked_get = tc.get("/admin/setup", follow_redirects=False)
        assert locked_get.status_code == 303
        assert locked_get.headers["location"] == "/admin"

        locked_post = tc.post(
            "/admin/setup",
            data={
                "username": "attacker",
                "password": "attacker-password",
                "confirm_password": "attacker-password",
            },
            follow_redirects=False,
        )
        assert locked_post.status_code == 403

        # Logout and sign back in with the new scrypt-hashed account
        from tests.conftest import extract_csrf

        csrf = extract_csrf(dash.text)
        tc.post("/admin/logout", data={"csrf_token": csrf}, follow_redirects=False)

        wrong_pw = tc.post(
            "/admin/login",
            data={"username": "tanvir", "password": "wrong-password"},
            follow_redirects=False,
        )
        assert wrong_pw.status_code == 401

        good_login = tc.post(
            "/admin/login",
            data={"username": "tanvir", "password": "strong-password-99"},
            follow_redirects=False,
        )
        assert good_login.status_code == 303
        assert good_login.headers["location"] == "/admin"
        dash2 = tc.get("/admin")
        assert dash2.status_code == 200
        csrf2 = extract_csrf(dash2.text)

        # Change username & password from Settings -> Account
        wrong_cur = tc.post(
            "/admin/account",
            data={
                "username": "tanvir_new",
                "current_password": "wrong-current-password",
                "new_password": "new-strong-password-88",
                "confirm_password": "new-strong-password-88",
                "csrf_token": csrf2,
            },
            headers={"X-CSRF-Token": csrf2},
        )
        assert wrong_cur.status_code == 400
        assert wrong_cur.json()["ok"] is False

        changed = tc.post(
            "/admin/account",
            data={
                "username": "tanvir_new",
                "current_password": "strong-password-99",
                "new_password": "new-strong-password-88",
                "confirm_password": "new-strong-password-88",
                "csrf_token": csrf2,
            },
            headers={"X-CSRF-Token": csrf2},
        )
        assert changed.status_code == 200
        assert changed.json() == {"ok": True, "username": "tanvir_new"}

        # Existing session stays valid immediately after rename
        assert tc.get("/admin").status_code == 200

        # Logout and verify old credentials fail while new credentials succeed
        tc.post("/admin/logout", data={"csrf_token": csrf2}, follow_redirects=False)
        old_fail = tc.post(
            "/admin/login",
            data={"username": "tanvir", "password": "strong-password-99"},
            follow_redirects=False,
        )
        assert old_fail.status_code == 401

        new_ok = tc.post(
            "/admin/login",
            data={"username": "tanvir_new", "password": "new-strong-password-88"},
            follow_redirects=False,
        )
        assert new_ok.status_code == 303
        assert new_ok.headers["location"] == "/admin"


def test_login_rate_limiting_blocks_brute_force_and_persists_across_restarts(
    client: TestClient, test_settings: Settings
):
    from app.main import create_app

    for _ in range(5):
        resp = client.post(
            "/admin/login",
            data={"username": test_settings.admin_username, "password": "wrong-password"},
            follow_redirects=False,
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/admin/login",
        data={
            "username": test_settings.admin_username,
            "password": test_settings.admin_password,
        },
        follow_redirects=False,
    )
    assert blocked.status_code == 429
    assert int(blocked.headers.get("retry-after", "0")) > 0
    assert "Too many failed sign-in attempts" in blocked.text

    # A fresh app instance (process restart or second worker) still enforces the lockout via SQLite
    restarted_app = create_app(test_settings)
    with TestClient(restarted_app) as restarted_client:
        still_blocked = restarted_client.post(
            "/admin/login",
            data={
                "username": test_settings.admin_username,
                "password": test_settings.admin_password,
            },
            follow_redirects=False,
        )
        assert still_blocked.status_code == 429
        assert int(still_blocked.headers.get("retry-after", "0")) > 0
