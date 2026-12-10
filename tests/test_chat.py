import threading
import time

from fastapi.testclient import TestClient

from tests.test_auth import _csrf_headers, client  # noqa: F401


def _get_valid_api_key(client: TestClient) -> str:
    client.post(
        "/api/auth/admin-login",
        json={"username": "admin", "password": "AdminPass123!"},
    )
    headers = _csrf_headers(client)
    res = client.post(
        "/api/keys",
        json={"name": "Chat Test Key", "rate_limit_rpm": 60},
        headers=headers,
    )
    return res.json()["plaintext_key"]


def test_worker_offline_and_ssrf_and_unsupported_model(client: TestClient):
    api_key = _get_valid_api_key(client)
    auth = {"Authorization": f"Bearer {api_key}"}

    # Unsupported model
    bad_model = client.post(
        "/v1/chat/completions",
        headers=auth,
        json={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert bad_model.status_code == 400
    assert bad_model.json()["error"]["code"] == "unsupported_model"

    # SSRF internal URL rejected
    ssrf = client.post(
        "/v1/chat/completions",
        headers=auth,
        json={
            "model": "qwen2.5-vl-3b",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "http://127.0.0.1:8080/secret.png"},
                        }
                    ],
                }
            ],
        },
    )
    assert ssrf.status_code == 400
    assert ssrf.json()["error"]["code"] == "invalid_image"

    # Worker offline returns structured 503 (never fake AI response)
    offline = client.post(
        "/v1/chat/completions",
        headers=auth,
        json={
            "model": "qwen2.5-vl-3b",
            "messages": [{"role": "user", "content": "Xin chào"}],
        },
    )
    assert offline.status_code == 503
    assert offline.json()["error"]["code"] == "worker_offline"


def test_end_to_end_streaming_and_non_streaming_via_worker_ws(client: TestClient):
    api_key = _get_valid_api_key(client)
    auth = {"Authorization": f"Bearer {api_key}"}

    with client.websocket_connect(
        "/internal/worker/connect",
        headers={"X-Worker-Token": "super-secret-worker-token"},
    ) as ws:
        ws.send_json(
            {
                "type": "hello",
                "worker_id": "test-t4x2-worker",
                "status": "READY",
                "model": "qwen2.5-vl-3b",
                "gpu_count": 2,
            }
        )
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome"

        # Background thread responds to worker job messages
        def _worker_responder():
            for _ in range(2):
                msg = ws.receive_json()
                if msg.get("type") == "execute_job":
                    jid = msg["job_id"]
                    ws.send_json({"type": "job_started", "job_id": jid})
                    ws.send_json({"type": "job_chunk", "job_id": jid, "delta": "Xin "})
                    ws.send_json({"type": "job_chunk", "job_id": jid, "delta": "chào!"})
                    ws.send_json(
                        {
                            "type": "job_complete",
                            "job_id": jid,
                            "text": "Xin chào!",
                            "input_tokens": 12,
                            "output_tokens": 3,
                            "latency_ms": 42,
                        }
                    )

        t = threading.Thread(target=_worker_responder, daemon=True)
        t.start()

        # Non-streaming request
        res1 = client.post(
            "/v1/chat/completions",
            headers=auth,
            json={
                "model": "qwen2.5-vl-3b",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": False,
            },
        )
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["choices"][0]["message"]["content"] == "Xin chào!"
        assert body1["usage"]["total_tokens"] == 15

        # Streaming SSE request
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers=auth,
            json={
                "model": "qwen2.5-vl-3b",
                "messages": [{"role": "user", "content": "Stream test"}],
                "stream": True,
            },
        ) as sse_res:
            assert sse_res.status_code == 200
            raw = "".join(sse_res.iter_text())
            assert "chat.completion.chunk" in raw
            assert "data: [DONE]" in raw
            assert "Xin " in raw

        t.join(timeout=3)
