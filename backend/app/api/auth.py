from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.permissions import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    get_current_user_from_session,
    verify_csrf,
)
from app.core.rate_limit import rate_limiter
from app.core.security import (
    generate_csrf_token,
    get_client_ip,
    hash_access_key,
    is_https_request,
    sign_session_token,
    verify_admin_password,
)
from app.database import get_db
from app.models import AccessKey, AuditLog, User, utcnow
from app.schemas.platform import (
    AccessKeyLoginRequest,
    AdminLoginRequest,
    LanguageUpdateRequest,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookies(
    response: Response, request: Request, user: User
) -> str:
    settings = get_settings()
    secure_cookie = is_https_request(request)
    session_token = sign_session_token(user.id, user.role)
    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.SESSION_TTL_SECONDS,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=settings.SESSION_TTL_SECONDS,
        httponly=False,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    return csrf_token


def _resolve_public_base_url(request: Request) -> str:
    settings = get_settings()
    if settings.PUBLIC_BASE_URL:
        return settings.PUBLIC_BASE_URL.strip().rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


@router.get("/csrf")
async def get_csrf_token(request: Request, response: Response):
    token = request.cookies.get(CSRF_COOKIE_NAME) or generate_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=False,
        secure=is_https_request(request),
        samesite="lax",
        path="/",
    )
    return {"csrf_token": token}


@router.post("/login")
async def login_with_access_key(
    body: AccessKeyLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip = get_client_ip(request)
    await rate_limiter.check_and_consume(f"login:{ip}", 20)

    key_hash = hash_access_key(body.access_key.strip())
    res = await db.execute(select(AccessKey).where(AccessKey.key_hash == key_hash))
    access_key = res.scalar_one_or_none()
    if not access_key:
        await record_audit_log(
            db, "auth.login_failed", ip_address=ip, details={"reason": "invalid_key"}
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_access_key", "message": "Access Key không hợp lệ."},
        )
    if access_key.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "revoked_access_key", "message": "Access Key đã bị thu hồi."},
        )
    if access_key.expires_at and access_key.expires_at.replace(tzinfo=timezone.utc) <= utcnow():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "expired_access_key", "message": "Access Key đã hết hạn."},
        )

    user_res = await db.execute(select(User).where(User.id == access_key.user_id))
    user = user_res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "Tài khoản không hoạt động."},
        )
    if user.is_suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "user_suspended",
                "message": f"Tài khoản đang bị tạm ngưng: {user.suspension_reason or 'Liên hệ quản trị viên.'}",
            },
        )

    now = utcnow()
    access_key.last_used_at = now
    user.last_login_at = now
    await db.commit()

    csrf_token = _set_auth_cookies(response, request, user)
    await record_audit_log(
        db,
        "auth.login_access_key",
        actor_user_id=user.id,
        target_type="access_key",
        target_id=access_key.id,
        ip_address=ip,
    )
    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "preferred_language": user.preferred_language,
        },
        "csrf_token": csrf_token,
    }


@router.post("/admin-login")
async def login_admin(
    body: AdminLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip = get_client_ip(request)
    await rate_limiter.check_and_consume(f"admin_login:{ip}", 10)
    settings = get_settings()

    if (
        body.username.strip() != settings.ADMIN_USERNAME
        or not verify_admin_password(
            body.password,
            settings.ADMIN_PASSWORD_HASH,
            settings.ADMIN_PASSWORD,
        )
    ):
        await record_audit_log(
            db,
            "auth.admin_login_failed",
            ip_address=ip,
            details={"username": body.username.strip()},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "Thông tin đăng nhập quản trị không đúng."},
        )

    res = await db.execute(select(User).where(User.username == settings.ADMIN_USERNAME))
    admin_user = res.scalar_one_or_none()
    if admin_user is None:
        admin_user = User(
            username=settings.ADMIN_USERNAME,
            display_name="Administrator",
            role="admin",
            daily_request_limit=5000,
            daily_token_limit=5000000,
        )
        db.add(admin_user)
    else:
        admin_user.role = "admin"
        admin_user.is_active = True
        admin_user.is_suspended = False
    admin_user.last_login_at = utcnow()
    await db.commit()
    await db.refresh(admin_user)

    csrf_token = _set_auth_cookies(response, request, admin_user)
    await record_audit_log(
        db,
        "auth.admin_login_success",
        actor_user_id=admin_user.id,
        ip_address=ip,
    )
    return {
        "user": {
            "id": admin_user.id,
            "username": admin_user.username,
            "display_name": admin_user.display_name,
            "role": admin_user.role,
            "preferred_language": admin_user.preferred_language,
        },
        "csrf_token": csrf_token,
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _: None = Depends(verify_csrf),
):
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.get("/me")
async def get_me(
    request: Request,
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    ak_res = await db.execute(
        select(AccessKey)
        .where(AccessKey.user_id == user.id)
        .order_by(desc(AccessKey.created_at))
    )
    access_keys = [
        {
            "id": k.id,
            "label": k.label,
            "masked_key": f"{k.key_prefix}********{k.key_last4}",
            "is_revoked": k.is_revoked,
            "expires_at": k.expires_at,
            "last_used_at": k.last_used_at,
            "created_at": k.created_at,
        }
        for k in ak_res.scalars().all()
    ]

    log_res = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action.like("auth.%"),
        )
        .order_by(desc(AuditLog.created_at))
        .limit(15)
    )
    login_history = [
        {
            "id": l.id,
            "action": l.action,
            "ip_address": l.ip_address,
            "created_at": l.created_at,
        }
        for l in log_res.scalars().all()
    ]

    base_url = _resolve_public_base_url(request)
    settings = get_settings()

    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "preferred_language": user.preferred_language,
            "daily_request_limit": user.daily_request_limit,
            "daily_token_limit": user.daily_token_limit,
            "created_at": user.created_at,
            "last_login_at": user.last_login_at,
        },
        "platform": {
            "api_base_url": f"{base_url}/v1",
            "default_model": settings.MODEL_DEFAULT_ID,
        },
        "access_keys": access_keys,
        "login_history": login_history,
    }


@router.patch("/language")
async def update_language(
    body: LanguageUpdateRequest,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    user.preferred_language = body.preferred_language
    await db.commit()
    return {"preferred_language": user.preferred_language}
