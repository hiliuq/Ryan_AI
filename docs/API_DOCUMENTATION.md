# Tài liệu OpenAI-Compatible API — Ryan_AI

## Base URL & Authentication

- Base URL: `https://<your-render-domain>/v1`
- Header xác thực: `Authorization: Bearer ryan-ai-...`

## Endpoints

### 1. `GET /v1/models`

Trả về danh sách model đang hỗ trợ (`qwen2.5-vl-3b`).

### 2. `POST /v1/chat/completions`

Hỗ trợ:
- `model`: `"qwen2.5-vl-3b"`
- `messages`: `system`, `user`, `assistant`, hỗ trợ văn bản và ảnh (`image_url` dạng `https://...` công khai hoặc `data:image/...;base64,...`)
- `temperature` (0.0 – 2.0), `top_p` (0.0 – 1.0), `max_tokens` (1 – 8192)
- `stream`: `true` (SSE) hoặc `false`

### Ví dụ với OpenAI Python SDK

```python
from openai import OpenAI

client = OpenAI(
    api_key="ryan-ai-...",
    base_url="https://<your-render-domain>/v1",
)

resp = client.chat.completions.create(
    model="qwen2.5-vl-3b",
    messages=[{"role": "user", "content": "Xin chào Ryan_AI"}],
    stream=True,
)
for chunk in resp:
    delta = chunk.choices[0].delta.content
    if delta:
        print(delta, end="", flush=True)
```

### Mã lỗi chuẩn hóa

- `401 invalid_api_key` / `revoked_api_key` / `expired_api_key`
- `400 unsupported_model` / `invalid_image`
- `429 rate_limit_exceeded` / `quota_exceeded`
- `503 worker_offline` / `model_loading` / `quota_exhausted` / `queue_timeout`
- `500 inference_error` / `server_error`
