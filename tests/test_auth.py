import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DB.name}"
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789abcdef"
os.environ["API_KEY_PEPPER"] = "test-pepper-0123456789abcdef0123456789abcdef"
os.environ["ADMIN_USERNAME"] = "admin"

from app.core.security import generate_access_key, hash_password  # noqa: E402

os.environ["ADMIN_PASSWORD_HASH"] = hash_password("AdminPass123!")

import hashlib  # noqa: E402

os.environ["WORKER_TOKEN_HASH"] = hashlib.sha256(b"super-secret-worker-token").hexdigest()

from app.config import get_settings  # noqa: E402
from app.database import reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    get_settings.cache_clear()
    reset_engine()
    app = create_app()
    with TestClient(app) as tc:
        yield tc


def _csrf_headers(tc: TestClient) -> dict:
    res = tc.get("/api/auth/csrf")
    token = res.json()["csrf_token"]
    return {"X-CSRF-Token": token}


def test_admin_login_and_access_key_lifecycle(client: TestClient):
    # Wrong password fails
    bad = client.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "wrong"},
    )
    assert bad.status_code == 401

    # Correct admin login succeeds
    ok = client.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "AdminPass123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["role"] == "admin"

    headers = _csrf_headers(client)

    # Create regular user
    u_res = client.post(
        "/api/admin/users",
        json={"username": "tester1", "daily_request_limit": 100},
        headers=headers,
    )
    assert u_res.status_code == 201
    user_id = u_res.json()["user"]["id"]

    # Issue access key
    ak_res = client.post(
        "/api/admin/access-keys",
        json={"user_id": user_id, "label": "Test Key", "expires_in_days": 7},
        headers=headers,
    )
    assert ak_res.status_code == 201
    ak_id = ak_res.json()["id"]
    plaintext_ak = ak_res.json()["plaintext_access_key"]
    assert plaintext_ak.startswith("ryan-ak-")

    # Logout admin
    assert client.post("/api/auth/logout", headers=headers).status_code == 200

    # Login as regular user via access key
    login_res = client.post("/api/auth/login", json={"access_key": plaintext_ak})
    assert login_res.status_code == 200
    assert login_res.json()["user"]["username"] == "tester1"

    # Regular user cannot access admin endpoints
    assert client.get("/api/admin/overview").status_code == 403

    # Mutation without CSRF is rejected
    assert client.post("/api/keys", json={"name": "no-csrf"}).status_code == 403

    # Re-login as admin and revoke access key
    client.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "AdminPass123!"},
    )
    headers = _csrf_headers(client)
    rev = client.post(f"/api/admin/access-keys/{ak_id}/revoke", headers=headers)
    assert rev.status_code == 200

    # Revoked access key cannot log in
    client.post("/api/auth/logout", headers=headers)
    revoked_login = client.post("/api/auth/login", json={"access_key": plaintext_ak})
    assert revoked_login.status_code == 401
