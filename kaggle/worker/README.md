# Kaggle GPU Worker — Qwen2.5-VL

## Worker 3B hiện tại

- Accelerator: **GPU T4 x2** (`NvidiaTeslaT4`)
- Internet: **Enabled** (để tải trọng số `Qwen/Qwen2.5-VL-3B-Instruct` từ Hugging Face và kết nối WSS ra Render)
- Kaggle Secrets (Add-ons -> Secrets):
  - `RYAN_RENDER_BASE_URL`: URL Render thực tế, ví dụ `https://ryan-ai-platform.onrender.com`
  - `RYAN_WORKER_TOKEN`: Worker token bí mật tương ứng với `WORKER_TOKEN_HASH` trên Render
  - `RYAN_WORKER_ID` (tùy chọn): mặc định `kaggle-t4x2-01`

## Worker 7B Abliterated

Mở notebook `ryan-ai-qwen25-vl-7b-abliterated.ipynb` trên Kaggle. Notebook mới dùng:

- Hugging Face model: `huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated`
- API model alias: `qwen2.5-vl-7b-abliterated`
- GPU: `NvidiaTeslaT4`
- `MAX_MODEL_LEN=4096` để giảm áp lực VRAM
- Fallback quantization 4-bit NF4 có sẵn trong worker

Repository đã public nên notebook clone trực tiếp bằng HTTPS; không cần
`GITHUB_TOKEN` hoặc secret repository. Chỉ cần giữ `RYAN_WORKER_TOKEN` trong
Kaggle Secrets.

Trước khi chạy notebook 7B, dừng notebook worker 3B cũ để tránh hai worker dùng chung dịch vụ.

## Đẩy & Chạy bằng Kaggle CLI

```bash
kaggle kernels push -p kaggle/worker --accelerator NvidiaTeslaT4
kaggle kernels status devryan12/ryan-ai-qwen2-5-vl-3b-worker
kaggle kernels logs devryan12/ryan-ai-qwen2-5-vl-3b-worker
```
