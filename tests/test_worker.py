from fastapi.testclient import TestClient

from tests.test_auth import client  # noqa: F401


def test_worker_auth_rejection_and_heartbeat(client: TestClient):
    # Invalid worker token rejected
    with client.websocket_connect("/internal/worker/connect") as ws:
        ws.send_json(
            {
                "type": "hello",
                "worker_id": "bad-worker",
                "worker_token": "wrong-token",
            }
        )
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "unauthorized"

    # Valid worker connects and updates status
    with client.websocket_connect(
        "/internal/worker/connect",
        headers={"X-Worker-Token": "super-secret-worker-token"},
    ) as ws:
        ws.send_json(
            {
                "type": "hello",
                "worker_id": "kaggle-t4x2-check",
                "status": "LOADING",
                "model": "qwen2.5-vl-3b",
                "gpu_count": 2,
            }
        )
        assert ws.receive_json()["type"] == "welcome"

        ws.send_json(
            {
                "type": "heartbeat",
                "worker_id": "kaggle-t4x2-check",
                "status": "READY",
                "gpu_count": 2,
                "active_jobs": 0,
            }
        )

        # Verify healthz reports READY worker
        hz = client.get("/healthz")
        assert hz.status_code == 200
        assert hz.json()["worker_cluster"] == "READY"

    # After WS disconnects, cluster returns to OFFLINE
    hz_after = client.get("/healthz")
    assert hz_after.status_code == 200
    assert hz_after.json()["worker_cluster"] == "OFFLINE"
