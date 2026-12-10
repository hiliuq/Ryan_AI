# Ryan_AI — Qwen3-VL-8B Cloud AI Platform

Nền tảng AI Cloud sử dụng **Qwen3-VL-8B-Instruct** chạy trực tiếp trên **Kaggle GPU (NVIDIA Tesla T4 x2)**, điều phối qua **Render Backend (FastAPI + PostgreSQL + WebSocket/SSE)** và giao diện web tối giản lấy cảm hứng từ **PHANTOM BY NULLDASH**.

## Kiến trúc tổng quan

```text
End Users (Web / OpenAI SDK)
        │ HTTPS / SSE
        ▼
Render Web Service (FastAPI + React + PostgreSQL)
        ▲ Outbound WSS + HTTPS
        │ (Heartbeat / Job Lease / Stream Chunks)
Kaggle Notebook Worker (Qwen3-VL-8B-Instruct on T4 x2)
```

## Cấu trúc thư mục

- `backend/` — FastAPI API Gateway, OpenAI-compatible `/v1/*`, Job Queue (PostgreSQL), Auth, API Key Manager (`ryan-ai-...`), WebSocket Worker Hub, Admin Dashboard API.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS Web Client (Chat Multimodal, API Dashboard, Settings, Admin Panel).
- `kaggle/worker/` — Kaggle Notebook Worker Agent chạy `Qwen/Qwen3-VL-8B-Instruct` trên T4 x2 và kết nối ngược ra Render qua WSS.
- `docs/` — Tài liệu kiến trúc, hướng dẫn thiết lập Kaggle, triển khai Render, tài liệu API, bảo mật và xử lý sự cố.
- `tests/` — Kiểm thử tự động cho Auth, API Keys, Chat/OpenAI API và Worker Protocol.

## Tài liệu chi tiết

- [Kiến trúc hệ thống](docs/ARCHITECTURE.md)
- [Thiết lập Kaggle Worker](docs/KAGGLE_SETUP.md)
- [Triển khai Render](docs/RENDER_DEPLOYMENT.md)
- [Tài liệu OpenAI-Compatible API](docs/API_DOCUMENTATION.md)
- [Bảo mật](docs/SECURITY.md)
- [Xử lý sự cố](docs/TROUBLESHOOTING.md)
