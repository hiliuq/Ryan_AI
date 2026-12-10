# Kiến trúc Hệ thống Ryan_AI

## Luồng dữ liệu tổng thể

```text
End Users (Web Client / OpenAI SDK)
        │ HTTPS / SSE (Bearer ryan-ai-... hoặc HttpOnly Session Cookie)
        ▼
Render Web Service (FastAPI + React Static Build + PostgreSQL)
        ▲ Outbound WSS (/internal/worker/connect + X-Worker-Token)
        │ Heartbeat (15s) / Job Dispatch / Token Stream / Cancellation
Kaggle Notebook Worker (NVIDIA Tesla T4 x2 — Qwen/Qwen2.5-VL-3B-Instruct)
```

## Các thành phần chính

1. **Render Web Service (`backend/app/main.py`)**:
   - Phục vụ đồng thời giao diện React đã build (`frontend/dist`) và API Backend.
   - Không chạy model LLM trên Render để tối ưu RAM/CPU và giữ chi phí thấp.
2. **PostgreSQL Database (`backend/app/models.py`)**:
   - Lưu trữ `users`, `access_keys`, `api_keys`, `conversations`, `messages`, `workers`, `jobs`, `usage_logs`, `audit_logs`, `system_settings`.
3. **Worker Hub (`backend/app/services/worker_manager.py`)**:
   - Quản lý kết nối WebSocket chủ động từ Kaggle Worker ra Render.
   - Theo dõi trạng thái: `OFFLINE`, `CONNECTING`, `LOADING`, `READY`, `BUSY`, `ERROR`, `DISCONNECTED`, `QUOTA_EXHAUSTED`.
   - Khi Worker mất kết nối hoặc quá hạn heartbeat (45s), lập tức đánh dấu `OFFLINE`, ngắt job đang chạy với trạng thái `INTERRUPTED` và trả lỗi có cấu trúc `worker_offline` (không bao giờ trả câu trả lời giả).
4. **Kaggle GPU Worker (`kaggle/worker/ryan_worker.py`)**:
   - Kiểm tra phần cứng thực tế (`nvidia-smi`, `torch.cuda.device_count()`).
   - Tải `Qwen/Qwen2.5-VL-3B-Instruct` một lần với `device_map="auto"` trên 2 GPU T4 (`float16`, fallback `4-bit nf4` nếu OOM).
   - Chạy self-test văn bản + hình ảnh trước khi chuyển sang trạng thái `READY`.
