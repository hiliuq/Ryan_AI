# Xử lý Sự cố (Troubleshooting)

1. **Lỗi `503 worker_offline`**:
   - Kaggle Notebook chưa chạy hoặc bị dừng sau 12 giờ.
   - Kiểm tra trạng thái: `kaggle kernels status devryan12/ryan-ai-qwen2-5-vl-3b-worker`.
   - Khởi động lại: `kaggle kernels push -p kaggle/worker --accelerator NvidiaTeslaT4`.
2. **Lỗi `503 model_loading`**:
   - Worker đã kết nối WebSocket nhưng đang tải trọng số `Qwen/Qwen2.5-VL-3B-Instruct` vào 2 GPU T4. Chờ 1–3 phút để trạng thái chuyển sang `READY`.
3. **Lỗi `gpu_oom` trên Kaggle**:
   - Đảm bảo Notebook đang chọn **GPU T4 x2** (`2 x 15GB VRAM`), không phải T4 đơn hoặc CPU.
   - Nếu vẫn thiếu VRAM khi dùng ảnh độ phân giải cao + context dài, Worker tự động kích hoạt chế độ `4-bit nf4` hoặc từ chối request vượt `MAX_MODEL_LEN`.
4. **Lỗi kết nối WebSocket `1008` trên Worker**:
   - Kiểm tra `RYAN_WORKER_TOKEN` trong Kaggle Secrets có khớp với SHA-256 hex `WORKER_TOKEN_HASH` trên Render hay không.
   - Kiểm tra `RYAN_RENDER_BASE_URL` phải bắt đầu bằng `https://` và không có đường dẫn thừa.
