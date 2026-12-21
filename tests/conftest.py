from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        agency_name="Test Studio",
        agency_contact="studio@example.com",
        whatsapp_number="",
        admin_username="admin",
        admin_password="test-password-123",
        secret_key="test-secret-key-not-for-production",
        app_base_url="http://testserver",
        database_path=str(tmp_path / "test_portal.db"),
        cookie_secure=False,
        seed_demo=False,
        session_max_age=3600,
    )


@pytest.fixture()
def client(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc


def extract_csrf(html: str) -> str:
    m = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html)
    assert m, "CSRF token meta tag not found in response HTML"
    return m.group(1)


@pytest.fixture()
def auth_client(client: TestClient, test_settings: Settings):
    resp = client.post(
        "/admin/login",
        data={
            "username": test_settings.admin_username,
            "password": test_settings.admin_password,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    dash = client.get("/admin")
    assert dash.status_code == 200
    csrf = extract_csrf(dash.text)
    return client, csrf
