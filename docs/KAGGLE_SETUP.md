# Hướng dẫn Thiết lập Kaggle GPU Worker

## 1. Chuẩn bị Secret trên Kaggle

Trong Kaggle Notebook -> **Add-ons** -> **Secrets**, tạo các biến bí mật:

| Secret Name | Giá trị | Ghi chú |
|---|---|---|
| `RYAN_RENDER_BASE_URL` | `https://<your-render-domain>.onrender.com` | Tùy chọn; worker mặc định dùng `https://ryan-ai-v6q3.onrender.com` |
| `RYAN_WORKER_TOKEN` | Chuỗi ngẫu nhiên bí mật | Phải khớp với `WORKER_TOKEN_HASH` (SHA-256 hex) trên Render |
| `RYAN_WORKER_ID` | `kaggle-t4x2-01` | Tùy chọn |

> **Quan trọng**: Tuyệt đối không dùng `KAGGLE_API_TOKEN` làm `RYAN_WORKER_TOKEN`.

## 2. Cấu hình Notebook

- **Accelerator**: `GPU T4 x2` (`NvidiaTeslaT4`)
- **Internet**: `On` (cần thiết để tải `Qwen/Qwen2.5-VL-3B-Instruct` từ Hugging Face và kết nối WSS ra Render)

## 3. Đẩy và chạy Worker qua Kaggle CLI

```bash
kaggle kernels push -p kaggle/worker --accelerator NvidiaTeslaT4
kaggle kernels status devryan12/ryan-ai-qwen2-5-vl-3b-worker
kaggle kernels logs devryan12/ryan-ai-qwen2-5-vl-3b-worker
```

## 4. Khởi động lại khi hết phiên (12h) hoặc hết Quota

- Phiên GPU Kaggle tối đa ~12 giờ/lần chạy và 30 giờ/tuần.
- Trước 11.5 giờ, Worker tự chuyển sang `QUOTA_EXHAUSTED` để bảo toàn trạng thái.
- Khi cần chạy lại, kiểm tra `kaggle quota` và thực hiện `kaggle kernels push -p kaggle/worker --accelerator NvidiaTeslaT4` hoặc nhấn **Run All** trên Kaggle UI.
