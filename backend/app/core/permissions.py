from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import rate_limiter
from app.core.security import hash_api_key, verify_session_token
from app.database import get_db
from app.models import ApiKey, UsageLog, User, utcnow

SESSION_COOKIE_NAME = "ryan_ai_session"
CSRF_COOKIE_NAME = "ryan_ai_csrf"


@dataclass
class AuthPrincipal:
    user: User
    api_key: Optional[ApiKey] = None
    via_session: bool = False


def verify_csrf(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get("x-csrf-token")
    if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_invalid", "message": "CSRF token không hợp lệ hoặc bị thiếu."},
        )


async def get_current_user_from_session(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    payload = verify_session_token(token or "")
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Phiên đăng nhập không hợp lệ hoặc đã hết hạn."},
        )
    user_id = payload.get("uid")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Tài khoản không tồn tại hoặc đã bị vô hiệu hóa."},
        )
    if user.is_suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "user_suspended", "message": "Tài khoản đang bị tạm ngưng."},
        )
    return user


async def get_current_admin_user(
    user: User = Depends(get_current_user_from_session),
) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "forbidden", "message": "Yêu cầu quyền quản trị viên."},
        )
    return user


async def _enforce_daily_quotas(
    db: AsyncSession,
    user: User,
    api_key: Optional[ApiKey],
) -> None:
    since = datetime.now(timezone.utc) - timedelta(days=1)
    user_req_count = (
        await db.scalar(
            select(func.count(UsageLog.id)).where(
                UsageLog.user_id == user.id, UsageLog.created_at >= since
            )
        )
        or 0
    )
    if user.daily_request_limit > 0 and user_req_count >= user.daily_request_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "quota_exceeded",
                "message": "Bạn đã đạt giới hạn số lượng yêu cầu trong 24 giờ.",
            },
        )
    if api_key and api_key.daily_request_limit > 0:
        key_req_count = (
            await db.scalar(
                select(func.count(UsageLog.id)).where(
                    UsageLog.api_key_id == api_key.id, UsageLog.created_at >= since
                )
            )
            or 0
        )
        if key_req_count >= api_key.daily_request_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "api_key_quota_exceeded",
                    "message": "API Key đã đạt giới hạn yêu cầu trong 24 giờ.",
                },
            )


async def get_api_key_principal(
    authorization: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> AuthPrincipal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_api_key", "message": "Thiếu Bearer API Key."},
        )
    raw_key = authorization[7:].strip()
    if not raw_key.startswith("ryan-ai-") or len(raw_key) < 24:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_api_key", "message": "API Key không hợp lệ."},
        )
    key_hash = hash_api_key(raw_key)
    res = await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
    api_key = res.scalar_one_or_none()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_api_key", "message": "API Key không hợp lệ."},
        )
    if api_key.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "revoked_api_key", "message": "API Key đã bị thu hồi."},
        )
    if api_key.expires_at and api_key.expires_at.replace(tzinfo=timezone.utc) <= utcnow():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "expired_api_key", "message": "API Key đã hết hạn."},
        )

    user_res = await db.execute(select(User).where(User.id == api_key.user_id))
    user = user_res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Chủ sở hữu API Key không hợp lệ."},
        )
    if user.is_suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "user_suspended", "message": "Tài khoản đang bị tạm ngưng."},
        )

    await rate_limiter.check_and_consume(
        f"apikey:{api_key.id}", api_key.rate_limit_rpm
    )
    await _enforce_daily_quotas(db, user, api_key)

    api_key.last_used_at = utcnow()
    api_key.total_requests = (api_key.total_requests or 0) + 1
    await db.commit()

    return AuthPrincipal(user=user, api_key=api_key, via_session=False)
