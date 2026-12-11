from fastapi.testclient import TestClient

from tests.test_auth import _csrf_headers, client  # noqa: F401


def _admin_login(tc: TestClient) -> dict:
    res = tc.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    return _csrf_headers(tc)


def test_admin_api_key_create_rotate_and_revoke(client: TestClient):
    headers = _admin_login(client)
    user_res = client.post(
        "/api/admin/users",
        json={"username": "api_owner", "daily_request_limit": 100},
        headers=headers,
    )
    assert user_res.status_code == 201
    user_id = user_res.json()["user"]["id"]

    create_res = client.post(
        "/api/admin/api-keys",
        json={
            "user_id": user_id,
            "name": "OpenAI Client",
            "rate_limit_rpm": 12,
            "daily_request_limit": 80,
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    first_key = create_res.json()["plaintext_key"]
    key_id = create_res.json()["id"]
    assert first_key.startswith("ryan-ai-")

    listed = client.get("/api/admin/api-keys")
    assert listed.status_code == 200
    row = next(item for item in listed.json()["api_keys"] if item["id"] == key_id)
    assert first_key not in str(row)
    assert row["masked_key"].startswith("ryan-ai-")

    rotated = client.post(
        f"/api/admin/api-keys/{key_id}/rotate",
        headers=headers,
    )
    assert rotated.status_code == 200
    second_key = rotated.json()["plaintext_key"]
    assert second_key != first_key

    assert client.get(
        "/v1/models", headers={"Authorization": f"Bearer {first_key}"}
    ).status_code == 401
    assert client.get(
        "/v1/models", headers={"Authorization": f"Bearer {second_key}"}
    ).status_code == 200

    revoked = client.post(
        f"/api/admin/api-keys/{key_id}/revoke",
        headers=headers,
    )
    assert revoked.status_code == 200
    assert client.get(
        "/v1/models", headers={"Authorization": f"Bearer {second_key}"}
    ).status_code == 401
