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


def test_password_change_revokes_other_active_sessions(tmp_path):
    from app.main import create_app
    from tests.conftest import extract_csrf

    cfg = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="owner",
        admin_password="initial-password-123",
        secret_key="test-secret-key-revocation",
        app_base_url="http://testserver",
        database_path=str(tmp_path / "revoke.db"),
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
    )
    app = create_app(cfg)
    with TestClient(app) as browser_a, TestClient(app) as browser_b:
        # Both browsers log in as the same admin user
        for tc in (browser_a, browser_b):
            r = tc.post(
                "/admin/login",
                data={"username": "owner", "password": "initial-password-123"},
                follow_redirects=False,
            )
            assert r.status_code == 303

        dash_a = browser_a.get("/admin")
        assert dash_a.status_code == 200
        assert browser_b.get("/admin").status_code == 200
        csrf_a = extract_csrf(dash_a.text)

        # Browser A changes password while keeping the exact same username
        changed = browser_a.post(
            "/admin/account",
            data={
                "username": "owner",
                "current_password": "initial-password-123",
                "new_password": "rotated-password-456",
                "confirm_password": "rotated-password-456",
                "csrf_token": csrf_a,
            },
            headers={"X-CSRF-Token": csrf_a},
        )
        assert changed.status_code == 200
        assert changed.json()["ok"] is True

        # Browser A remains logged in via reissued session cookie
        assert browser_a.get("/admin").status_code == 200

        # Browser B's older session is immediately revoked
        revoked = browser_b.get("/admin", follow_redirects=False)
        assert revoked.status_code == 303
        assert revoked.headers["location"] == "/admin/login"


def test_setup_token_and_scheme_aware_origin_validation(tmp_path):
    import re
    from app.main import create_app

    cfg = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="",
        secret_key="test-secret-setup-token",
        app_base_url="http://testserver",
        database_path=str(tmp_path / "setup_tok.db"),
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
        setup_token="one-time-bootstrap-secret",
    )
    app = create_app(cfg)
    with TestClient(app) as tc:
        page = tc.get("/admin/setup")
        assert page.status_code == 200
        assert 'name="setup_token"' in page.text
        setup_csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', page.text).group(1)

        # Scheme mismatch on same host is rejected (http request with https Origin)
        scheme_mismatch = tc.post(
            "/admin/setup",
            data={
                "username": "owner",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "setup_token": "one-time-bootstrap-secret",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "https://testserver"},
            follow_redirects=False,
        )
        assert scheme_mismatch.status_code == 403

        # Wrong setup token is rejected
        wrong_tok = tc.post(
            "/admin/setup",
            data={
                "username": "owner",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "setup_token": "wrong-token",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert wrong_tok.status_code == 403
        assert "Invalid setup token" in wrong_tok.text

        # Overly long password is rejected cleanly
        too_long = tc.post(
            "/admin/setup",
            data={
                "username": "owner",
                "password": "a" * 300,
                "confirm_password": "a" * 300,
                "setup_token": "one-time-bootstrap-secret",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert too_long.status_code == 400
        assert "at most 256" in too_long.text

        # Matching Origin scheme + valid setup token succeeds
        ok = tc.post(
            "/admin/setup",
            data={
                "username": "owner",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "setup_token": "one-time-bootstrap-secret",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert ok.status_code == 303
        assert ok.headers["location"] == "/admin"


def test_admin_security_headers_and_allowed_hosts(auth_client, tmp_path):
    from app.main import create_app

    client, _csrf = auth_client
    for path in ("/admin", "/admin/login"):
        resp = client.get(path, follow_redirects=False)
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        csp = resp.headers.get("content-security-policy") or ""
        assert "frame-ancestors 'none'" in csp
        assert "script-src 'self'" in csp

    # Oversized login password is rejected cleanly without error
    giant_pw = client.post(
        "/admin/login",
        data={"username": "admin", "password": "x" * 1000},
        follow_redirects=False,
    )
    assert giant_pw.status_code == 401

    # TrustedHostMiddleware rejects untrusted Host headers while keeping localhost/127.0.0.1 for health checks
    strict_cfg = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="test-password-123",
        secret_key="test-secret-hosts",
        app_base_url="https://status.example.com",
        database_path=str(tmp_path / "hosts.db"),
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
        allowed_hosts=("status.example.com",),
    )
    strict_app = create_app(strict_cfg)
    with TestClient(strict_app) as tc:
        bad_host = tc.get("/health", headers={"Host": "attacker.example"})
        assert bad_host.status_code == 400
        good_host = tc.get("/health", headers={"Host": "status.example.com"})
        assert good_host.status_code == 200
        health_local = tc.get("/health", headers={"Host": "127.0.0.1:8000"})
        assert health_local.status_code == 200

        # Admin pages set Cache-Control: no-store, private while static files remain cacheable
        login_resp = tc.get("/admin/login", headers={"Host": "status.example.com"})
        assert "no-store" in (login_resp.headers.get("cache-control") or "")
        css_resp = tc.get("/static/css/styles.css", headers={"Host": "status.example.com"})
        assert css_resp.status_code == 200
        assert "no-store" not in (css_resp.headers.get("cache-control") or "")


def test_logout_and_env_password_rotation_invalidate_copied_cookies(tmp_path):
    from app.main import create_app
    from tests.conftest import extract_csrf

    db_path = str(tmp_path / "env_rotate.db")
    cfg1 = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="env-password-one",
        secret_key="a" * 40,
        app_base_url="http://testserver",
        database_path=db_path,
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
    )
    app1 = create_app(cfg1)
    with TestClient(app1) as browser_a, TestClient(app1) as browser_b:
        r = browser_a.post(
            "/admin/login",
            data={"username": "admin", "password": "env-password-one"},
            follow_redirects=False,
        )
        assert r.status_code == 303
        copied_cookie = browser_a.cookies.get(SESSION_COOKIE_NAME)
        assert copied_cookie

        # Browser B uses a copy of the exact same session cookie
        browser_b.cookies.set(SESSION_COOKIE_NAME, copied_cookie)
        assert browser_b.get("/admin").status_code == 200

        # Browser A logs out -> bumps session_version so copied cookie stops working immediately
        csrf_a = extract_csrf(browser_a.get("/admin").text)
        browser_a.post("/admin/logout", data={"csrf_token": csrf_a}, follow_redirects=False)
        revoked = browser_b.get("/admin", follow_redirects=False)
        assert revoked.status_code == 303
        assert revoked.headers["location"] == "/admin/login"

        # Log in again, then restart app with a changed ADMIN_PASSWORD in .env
        browser_a.post(
            "/admin/login",
            data={"username": "admin", "password": "env-password-one"},
            follow_redirects=False,
        )
        fresh_cookie = browser_a.cookies.get(SESSION_COOKIE_NAME)
        assert browser_a.get("/admin").status_code == 200

    cfg2 = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="env-password-two",
        secret_key="a" * 40,
        app_base_url="http://testserver",
        database_path=db_path,
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
    )
    app2 = create_app(cfg2)
    with TestClient(app2) as restarted:
        restarted.cookies.set(SESSION_COOKIE_NAME, fresh_cookie)
        stale = restarted.get("/admin", follow_redirects=False)
        assert stale.status_code == 303
        assert stale.headers["location"] == "/admin/login"


def test_oversized_and_newline_usernames_not_stored_and_proxy_https_setup_works(tmp_path):
    import re
    from app.database import get_db
    from app.main import create_app

    db_path = str(tmp_path / "proxy_and_user.db")
    cfg = Settings(
        agency_name="Briefline",
        agency_contact="contact@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="",
        secret_key="b" * 40,
        app_base_url="https://status.example.com",
        database_path=db_path,
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
    )
    app = create_app(cfg)
    with TestClient(app) as tc:
        # Setup over HTTP behind an HTTPS proxy succeeds when Origin matches APP_BASE_URL
        setup_page = tc.get("/admin/setup")
        setup_csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', setup_page.text).group(1)
        ok = tc.post(
            "/admin/setup",
            data={
                "username": "owner",
                "password": "strong-password-99",
                "confirm_password": "strong-password-99",
                "csrf_token": setup_csrf,
            },
            headers={"Origin": "https://status.example.com"},
            follow_redirects=False,
        )
        assert ok.status_code == 303

        # Oversized & newline-injected usernames are rejected cleanly and never persisted verbatim
        huge_user = "a" * 50000
        bad1 = tc.post(
            "/admin/login",
            data={"username": huge_user, "password": "wrong"},
            follow_redirects=False,
        )
        assert bad1.status_code == 401
        bad2 = tc.post(
            "/admin/login",
            data={"username": "admin\nFAKE LOG LINE", "password": "wrong"},
            follow_redirects=False,
        )
        assert bad2.status_code == 401

    with get_db(db_path) as conn:
        rows = conn.execute("SELECT username FROM login_attempts").fetchall()
        assert len(rows) == 2
        assert all(r["username"] == "__invalid__" for r in rows)


def test_demo_mode_one_click_entry_guards_and_reset(client: TestClient, tmp_path):
    import re
    from app.database import get_db, list_projects
    from app.main import create_app
    from app.seed import reset_demo_data
    from tests.conftest import extract_csrf

    # Demo login endpoint must be disabled (404) when DEMO_MODE=false
    assert client.post("/admin/demo-login", follow_redirects=False).status_code == 404

    db_path = str(tmp_path / "demo_mode.db")
    demo_cfg = Settings(
        agency_name="Briefline",
        agency_contact="hello@example.com",
        whatsapp_number="",
        admin_username="demo",
        admin_password="",
        secret_key="d" * 40,
        app_base_url="http://testserver",
        database_path=db_path,
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
        demo_mode=True,
        demo_reset_minutes=30,
    )
    app = create_app(demo_cfg)
    with TestClient(app) as visitor_a, TestClient(app) as visitor_b:
        # Unauthenticated /admin redirects to /admin/login (skips /admin/setup)
        r = visitor_a.get("/admin", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/admin/login"

        login_page = visitor_a.get("/admin/login")
        assert login_page.status_code == 200
        assert "Open admin demo" in login_page.text
        assert "Preview client page" in login_page.text

        # Sample client preview URL on login page works immediately
        m_portal = re.search(r'href="([^"]+/p/[^"]+)"', login_page.text)
        assert m_portal
        portal_path = m_portal.group(1).replace("http://testserver", "")
        assert visitor_a.get(portal_path).status_code == 200

        # Cross-origin demo-login is blocked
        bad_origin = visitor_a.post(
            "/admin/demo-login",
            headers={"Origin": "https://evil.example"},
            follow_redirects=False,
        )
        assert bad_origin.status_code == 403

        # 1-click demo login works for both visitors
        for tc in (visitor_a, visitor_b):
            ok = tc.post(
                "/admin/demo-login",
                headers={"Origin": "http://testserver"},
                follow_redirects=False,
            )
            assert ok.status_code == 303
            assert ok.headers["location"] == "/admin"

        dash_a = visitor_a.get("/admin")
        assert dash_a.status_code == 200
        assert "Live demo" in dash_a.text
        assert "Account changes are disabled in live demo mode" in dash_a.text
        csrf_a = extract_csrf(dash_a.text)

        # Account mutation is blocked server-side in demo mode
        acct_blocked = visitor_a.post(
            "/admin/account",
            data={
                "username": "hijacker",
                "current_password": "anything",
                "new_password": "new-password-123",
                "confirm_password": "new-password-123",
                "csrf_token": csrf_a,
            },
            headers={"X-CSRF-Token": csrf_a},
        )
        assert acct_blocked.status_code == 403
        assert acct_blocked.json()["ok"] is False

        # Visitor A logging out does NOT kick out concurrent Visitor B
        visitor_a.post("/admin/logout", data={"csrf_token": csrf_a}, follow_redirects=False)
        assert visitor_b.get("/admin").status_code == 200

        # Visitor B creates a temporary project, then reset_demo_data restores 2 clean projects
        csrf_b = extract_csrf(visitor_b.get("/admin").text)
        visitor_b.post(
            "/admin/projects",
            data={
                "client_name": "Temp Visitor Co",
                "title": "Throwaway Test",
                "status": "in_progress",
                "csrf_token": csrf_b,
            },
            follow_redirects=False,
        )
        with get_db(db_path) as conn:
            assert len(list_projects(conn, archived=False)) == 3

        reset_demo_data(db_path, default_contact="hello@example.com")
        with get_db(db_path) as conn:
            assert len(list_projects(conn, archived=False)) == 2
        # Active visitor session survives reset cleanly
        assert visitor_b.get("/admin").status_code == 200
