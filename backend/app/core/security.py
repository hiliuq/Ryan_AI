import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from io import BytesIO
from typing import Any, Optional, Tuple
from urllib.parse import urlparse

import bcrypt
from fastapi import HTTPException, Request, status
from PIL import Image

from app.config import get_settings

API_KEY_PREFIX = "ryan-ai-"
ACCESS_KEY_PREFIX = "ryan-ak-"
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}


def generate_api_key() -> Tuple[str, str, str, str]:
    """Return (plaintext_key, key_prefix, key_last4, key_hash)."""
    settings = get_settings()
    raw = secrets.token_hex(24)  # 48 hex chars (192 bits)
    plaintext = f"{API_KEY_PREFIX}{raw}"
    key_prefix = plaintext[:14]
    key_last4 = plaintext[-4:]
    key_hash = hash_api_key(plaintext, settings.API_KEY_PEPPER)
    return plaintext, key_prefix, key_last4, key_hash


def hash_api_key(plaintext: str, pepper: Optional[str] = None) -> str:
    secret = (pepper or get_settings().API_KEY_PEPPER).encode("utf-8")
    return hmac.new(secret, plaintext.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_access_key() -> Tuple[str, str, str, str]:
    """Return (plaintext_key, key_prefix, key_last4, key_hash)."""
    settings = get_settings()
    raw = secrets.token_hex(20)
    plaintext = f"{ACCESS_KEY_PREFIX}{raw}"
    key_prefix = plaintext[:14]
    key_last4 = plaintext[-4:]
    key_hash = hash_access_key(plaintext, settings.SECRET_KEY)
    return plaintext, key_prefix, key_last4, key_hash


def hash_access_key(plaintext: str, secret: Optional[str] = None) -> str:
    key = (secret or get_settings().SECRET_KEY).encode("utf-8")
    return hmac.new(key, plaintext.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def verify_admin_password(
    password: str,
    password_hash: str = "",
    plaintext_password: str = "",
) -> bool:
    """Verify an admin password, preferring bcrypt over Render plaintext secret."""
    if password_hash:
        return verify_password(password, password_hash)
    if plaintext_password:
        return hmac.compare_digest(password, plaintext_password)
    return False


def verify_worker_token(token: str) -> bool:
    settings = get_settings()
    expected_hash = (settings.WORKER_TOKEN_HASH or "").strip().lower()
    if not token or not expected_hash:
        return False
    candidate_sha256 = hashlib.sha256(token.encode("utf-8")).hexdigest().lower()
    if hmac.compare_digest(candidate_sha256, expected_hash):
        return True
    candidate_hmac = hmac.new(
        settings.SECRET_KEY.encode("utf-8"), token.encode("utf-8"), hashlib.sha256
    ).hexdigest().lower()
    return hmac.compare_digest(candidate_hmac, expected_hash)


def sign_session_token(user_id: str, role: str, ttl_seconds: Optional[int] = None) -> str:
    settings = get_settings()
    ttl = ttl_seconds or settings.SESSION_TTL_SECONDS
    payload = {
        "uid": user_id,
        "role": role,
        "exp": int(time.time()) + ttl,
        "jti": secrets.token_hex(12),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(
        settings.SECRET_KEY.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{encoded}.{sig}"


def verify_session_token(token: str) -> Optional[dict[str, Any]]:
    if not token or "." not in token:
        return None
    settings = get_settings()
    try:
        encoded, sig = token.split(".", 1)
        expected_sig = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padding = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + padding).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "")
    if proto:
        return proto.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_image_url(url: str) -> str:
    """Validate multimodal image input (safe data URI or SSRF-checked HTTPS URL)."""
    settings = get_settings()
    if not url or not isinstance(url, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_image", "message": "URL hình ảnh không hợp lệ."},
        )
    url = url.strip()
    if len(url) > settings.MAX_IMAGE_BYTES * 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_image",
                "message": "Kích thước dữ liệu ảnh vượt quá giới hạn cho phép.",
            },
        )

    if url.startswith("data:"):
        if ";base64," not in url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "invalid_image",
                    "message": "Data URI ảnh phải sử dụng mã hóa base64.",
                },
            )
        header, b64_data = url.split(";base64,", 1)
        mime = header[5:].lower()
        if mime not in ALLOWED_IMAGE_MIMES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "invalid_image",
                    "message": f"Định dạng ảnh không được hỗ trợ: {mime}",
                },
            )
        try:
            raw = base64.b64decode(b64_data, validate=True)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "invalid_image", "message": "Base64 ảnh bị lỗi."},
            )
        if len(raw) > settings.MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "invalid_image",
                    "message": "Ảnh vượt quá giới hạn dung lượng 8MB.",
                },
            )
        try:
            with Image.open(BytesIO(raw)) as img:
                img.verify()
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "invalid_image",
                    "message": "Tệp ảnh không hợp lệ hoặc bị hỏng.",
                },
            )
        return url

    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_image",
                "message": "Chỉ hỗ trợ URL ảnh HTTPS công khai hoặc Data URI base64.",
            },
        )
    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "127.0.0.1", "::1"} or hostname.endswith(".local"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_image",
                "message": "URL ảnh trỏ đến địa chỉ nội bộ bị từ chối.",
            },
        )
    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_image",
                "message": "Không thể phân giải tên miền của URL ảnh.",
            },
        )
    if not addr_info:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_image", "message": "URL ảnh không hợp lệ."},
        )
    for info in addr_info:
        ip_str = info[4][0]
        if not _is_public_ip(ip_str):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "invalid_image",
                    "message": "URL ảnh không được trỏ vào dải IP nội bộ/riêng tư.",
                },
            )
    return url
