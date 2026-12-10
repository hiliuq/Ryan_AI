# Kaggle GPU Worker — Qwen2.5-VL-3B-Instruct

## Yêu cầu Kaggle Notebook

- Accelerator: **GPU T4 x2** (`NvidiaTeslaT4`)
- Internet: **Enabled** (để tải trọng số `Qwen/Qwen2.5-VL-3B-Instruct` từ Hugging Face và kết nối WSS ra Render)
- Kaggle Secrets (Add-ons -> Secrets):
  - `RYAN_RENDER_BASE_URL`: URL Render thực tế, ví dụ `https://ryan-ai-platform.onrender.com`
  - `RYAN_WORKER_TOKEN`: Worker token bí mật tương ứng với `WORKER_TOKEN_HASH` trên Render
  - `RYAN_WORKER_ID` (tùy chọn): mặc định `kaggle-t4x2-01`

## Đẩy & Chạy bằng Kaggle CLI

```bash
kaggle kernels push -p kaggle/worker --accelerator NvidiaTeslaT4
kaggle kernels status devryan12/ryan-ai-qwen2-5-vl-3b-worker
kaggle kernels logs devryan12/ryan-ai-qwen2-5-vl-3b-worker
```
