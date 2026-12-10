# Hướng dẫn Triển khai lên Render

## 1. Chuẩn bị giá trị bí mật (chạy cục bộ, KHÔNG commit)

Sinh các giá trị cần thiết bằng Python:

```python
import hashlib, secrets, bcrypt

secret_key = secrets.token_hex(32)
pepper = secrets.token_hex(32)
worker_token = secrets.token_urlsafe(36)
worker_token_hash = hashlib.sha256(worker_token.encode()).hexdigest()
admin_pw_hash = bcrypt.hashpw(b"MAT_KHAU_ADMIN_MANH", bcrypt.gensalt()).decode()

print("SECRET_KEY=", secret_key)
print("API_KEY_PEPPER=", pepper)
print("RYAN_WORKER_TOKEN (cho Kaggle Secret)=", worker_token)
print("WORKER_TOKEN_HASH (cho Render Env)=", worker_token_hash)
print("ADMIN_PASSWORD_HASH (cho Render Env)=", admin_pw_hash)
```

## 2. Triển khai bằng Render Blueprint (`render.yaml`)

1. Đăng nhập [Render Dashboard](https://dashboard.render.com).
2. Chọn **New +** -> **Blueprint** -> kết nối GitHub repository `hiliuq/Ryan_AI` (branch `main`).
3. Render sẽ đọc `render.yaml` để tạo:
   - PostgreSQL Database (`ryan-ai-db`)
   - Docker Web Service (`ryan-ai-platform`, build đồng thời Frontend + Backend).
4. Trong **Environment** của `ryan-ai-platform`, nhập:
   - `WORKER_TOKEN_HASH`
   - `ADMIN_USERNAME` (mặc định `admin`)
   - `ADMIN_PASSWORD_HASH` (bcrypt, được ưu tiên)
   - hoặc `ADMIN_PASSWORD` (mật khẩu plaintext lưu trực tiếp dưới dạng Render Secret; dùng khi không có shell)
   - `PUBLIC_BASE_URL` = URL Render cấp (ví dụ `https://ryan-ai-platform.onrender.com`)
5. Kiểm tra `/healthz` trả về `{"status": "ok", "database": "connected"}`.
