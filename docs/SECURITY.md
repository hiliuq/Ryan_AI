# Bảo mật Hệ thống Ryan_AI

- **Tách biệt thông tin xác thực**:
  - `KAGGLE_API_TOKEN` chỉ dùng cho Kaggle CLI quản lý kernel, tuyệt đối không lưu trong repo hay backend.
  - `RYAN_WORKER_TOKEN` chỉ lưu trong Kaggle Secrets và đối chiếu qua `WORKER_TOKEN_HASH` (SHA-256/HMAC) bằng `hmac.compare_digest`.
  - Access Key (`ryan-ak-...`) dùng để đăng nhập nền tảng Web; API Key (`ryan-ai-...`) chỉ dùng cho API `/v1/*`.
- **Không lưu plaintext API Key / Access Key**: Mọi key chỉ hiển thị 1 lần lúc tạo/rotate và chỉ lưu HMAC-SHA256 kèm pepper (`API_KEY_PEPPER` / `SECRET_KEY`).
- **Session & CSRF**: Cookie `HttpOnly`, `SameSite=Lax`, `Secure` trên HTTPS; mọi request thay đổi trạng thái qua cookie bắt buộc gửi `X-CSRF-Token`.
- **Chống SSRF cho ảnh đầu vào**: Chỉ cho phép `data:image/(png|jpeg|jpg|webp|gif);base64,...` hợp lệ hoặc `https://` có IP phân giải thuộc dải công khai (chặn `127.0.0.1`, `169.254.169.254`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `::1`, `file://`).
- **Cách ly người dùng & Kiểm soát truy cập**: Người dùng chỉ đọc/quản lý key và hội thoại của chính mình; endpoint `/api/admin/*` yêu cầu vai trò `admin`; mọi hành động nhạy cảm được ghi vào `audit_logs`.
