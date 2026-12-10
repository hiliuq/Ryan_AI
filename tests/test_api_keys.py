import pytest
from fastapi.testclient import TestClient

from tests.test_auth import _csrf_headers, client  # noqa: F401


def test_api_key_generation_masking_rotation_revocation(client: TestClient):
    # Login admin
    res = client.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    headers = _csrf_headers(client)

    # Create API key
    create_res = client.post(
        "/api/keys",
        json={"name": "SDK Client", "rate_limit_rpm": 5, "daily_request_limit": 50},
        headers=headers,
    )
    assert create_res.status_code == 201
    data = create_res.json()
    key_id = data["key"]["id"]
    plaintext = data["plaintext_key"]
    assert plaintext.startswith("ryan-ai-")
    assert len(plaintext) >= 56

    # List API keys never exposes plaintext
    list_res = client.get("/api/keys")
    assert list_res.status_code == 200
    listed = next(k for k in list_res.json()["keys"] if k["id"] == key_id)
    assert plaintext not in str(listed)
    assert listed["masked_key"].startswith("ryan-ai-*")

    # Rotate API key
    rot_res = client.post(f"/api/keys/{key_id}/rotate", headers=headers)
    assert rot_res.status_code == 200
    new_plaintext = rot_res.json()["plaintext_key"]
    assert new_plaintext != plaintext
    assert new_plaintext.startswith("ryan-ai-")

    # Old key fails on /v1/models
    old_models = client.get(
        "/v1/models", headers={"Authorization": f"Bearer {plaintext}"}
    )
    assert old_models.status_code == 401

    # New key succeeds on /v1/models
    ok_models = client.get(
        "/v1/models", headers={"Authorization": f"Bearer {new_plaintext}"}
    )
    assert ok_models.status_code == 200
    assert ok_models.json()["data"][0]["id"] == "qwen2.5-vl-3b"

    # Revoke key immediately blocks usage
    rev_res = client.post(f"/api/keys/{key_id}/revoke", headers=headers)
    assert rev_res.status_code == 200
    rev_models = client.get(
        "/v1/models", headers={"Authorization": f"Bearer {new_plaintext}"}
    )
    assert rev_models.status_code == 401
