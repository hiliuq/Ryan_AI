from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import get_current_admin_user, verify_csrf
from app.core.security import generate_access_key, generate_api_key, get_client_ip
from app.database import get_db
from app.models import (
    AccessKey,
    ApiKey,
    AuditLog,
    Job,
    SystemSetting,
    UsageLog,
    User,
    Worker,
)
from app.schemas.platform import (
    AdminCreateAccessKeyRequest,
    AdminCreateApiKeyRequest,
    AdminCreateUserRequest,
    AdminSettingsUpdateRequest,
    AdminUpdateUserRequest,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
async def admin_overview(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    total_users = await db.scalar(select(func.count(User.id))) or 0
    active_api_keys = (
        await db.scalar(
            select(func.count(ApiKey.id)).where(ApiKey.is_revoked.is_(False))
        )
        or 0
    )
    active_access_keys = (
        await db.scalar(
            select(func.count(AccessKey.id)).where(AccessKey.is_revoked.is_(False))
        )
        or 0
    )
    queue_length = (
        await db.scalar(
            select(func.count(Job.id)).where(
                Job.status.in_(["QUEUED", "LEASED", "RUNNING", "STREAMING"])
            )
        )
        or 0
    )

    since = datetime.now(timezone.utc) - timedelta(days=1)
    usage_24h = (
        await db.execute(
            select(
                func.count(UsageLog.id).label("requests"),
                func.sum(case((UsageLog.success.is_(True), 1), else_=0)).label(
                    "success"
                ),
                func.sum(case((UsageLog.success.is_(False), 1), else_=0)).label(
                    "failed"
                ),
                func.coalesce(func.sum(UsageLog.total_tokens), 0).label("tokens"),
            ).where(UsageLog.created_at >= since)
        )
    ).one()

    workers_res = await db.execute(select(Worker).order_by(desc(Worker.updated_at)))
    workers = [
        {
            "worker_id": w.worker_id,
            "status": w.status,
            "model_id": w.model_id,
            "gpu_count": w.gpu_count,
            "gpu_info": w.gpu_info,
            "runtime_version": w.runtime_version,
            "active_jobs": w.active_jobs,
            "last_error": w.last_error,
            "last_heartbeat_at": w.last_heartbeat_at,
            "uptime_seconds": w.uptime_seconds,
        }
        for w in workers_res.scalars().all()
    ]

    return {
        "total_users": int(total_users),
        "active_api_keys": int(active_api_keys),
        "active_access_keys": int(active_access_keys),
        "queue_length": int(queue_length),
        "usage_24h": {
            "requests": int(usage_24h.requests or 0),
            "success": int(usage_24h.success or 0),
            "failed": int(usage_24h.failed or 0),
            "tokens": int(usage_24h.tokens or 0),
        },
        "workers": workers,
    }


@router.get("/users")
async def list_users(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User).order_by(desc(User.created_at)))
    return {
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "display_name": u.display_name,
                "role": u.role,
                "is_active": u.is_active,
                "is_suspended": u.is_suspended,
                "suspension_reason": u.suspension_reason,
                "daily_request_limit": u.daily_request_limit,
                "daily_token_limit": u.daily_token_limit,
                "created_at": u.created_at,
                "last_login_at": u.last_login_at,
            }
            for u in res.scalars().all()
        ]
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminCreateUserRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(
        select(User).where(User.username == body.username.strip())
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": "Username đã tồn tại."},
        )
    u = User(
        username=body.username.strip(),
        display_name=(body.display_name or body.username).strip(),
        role=body.role,
        daily_request_limit=body.daily_request_limit,
        daily_token_limit=body.daily_token_limit,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    await record_audit_log(
        db,
        "admin.user_created",
        actor_user_id=admin.id,
        target_type="user",
        target_id=u.id,
        ip_address=get_client_ip(request),
    )
    return {"user": {"id": u.id, "username": u.username, "role": u.role}}


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    body: AdminUpdateUserRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User).where(User.id == user_id))
    u = res.scalar_one_or_none()
    if not u:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy người dùng."},
        )
    if body.is_suspended is not None:
        u.is_suspended = body.is_suspended
    if body.suspension_reason is not None:
        u.suspension_reason = body.suspension_reason
    if body.daily_request_limit is not None:
        u.daily_request_limit = body.daily_request_limit
    if body.daily_token_limit is not None:
        u.daily_token_limit = body.daily_token_limit
    if body.is_active is not None:
        u.is_active = body.is_active
    await db.commit()
    await record_audit_log(
        db,
        "admin.user_updated",
        actor_user_id=admin.id,
        target_type="user",
        target_id=u.id,
        ip_address=get_client_ip(request),
        details=body.model_dump(exclude_none=True),
    )
    return {"status": "updated"}


@router.get("/access-keys")
async def list_access_keys(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(AccessKey, User.username)
        .join(User, AccessKey.user_id == User.id)
        .order_by(desc(AccessKey.created_at))
    )
    return {
        "access_keys": [
            {
                "id": ak.id,
                "user_id": ak.user_id,
                "username": uname,
                "label": ak.label,
                "masked_key": f"{ak.key_prefix}********{ak.key_last4}",
                "is_revoked": ak.is_revoked,
                "expires_at": ak.expires_at,
                "last_used_at": ak.last_used_at,
                "created_at": ak.created_at,
            }
            for ak, uname in res.all()
        ]
    }


@router.post("/access-keys", status_code=status.HTTP_201_CREATED)
async def create_access_key(
    body: AdminCreateAccessKeyRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    user_res = await db.execute(select(User).where(User.id == body.user_id))
    target = user_res.scalar_one_or_none()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy người dùng."},
        )
    plaintext, prefix, last4, key_hash = generate_access_key()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)
        if body.expires_in_days
        else None
    )
    ak = AccessKey(
        user_id=target.id,
        label=body.label.strip(),
        key_prefix=prefix,
        key_last4=last4,
        key_hash=key_hash,
        expires_at=expires_at,
        created_by=admin.id,
    )
    db.add(ak)
    await db.commit()
    await db.refresh(ak)
    await record_audit_log(
        db,
        "admin.access_key_created",
        actor_user_id=admin.id,
        target_type="access_key",
        target_id=ak.id,
        ip_address=get_client_ip(request),
        details={"user_id": target.id, "label": ak.label},
    )
    return {
        "id": ak.id,
        "plaintext_access_key": plaintext,
        "masked_key": f"{prefix}********{last4}",
        "expires_at": ak.expires_at,
    }


@router.post("/access-keys/{key_id}/revoke")
async def admin_revoke_access_key(
    key_id: str,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(AccessKey).where(AccessKey.id == key_id))
    ak = res.scalar_one_or_none()
    if not ak:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy Access Key."},
        )
    ak.is_revoked = True
    await db.commit()
    await record_audit_log(
        db,
        "admin.access_key_revoked",
        actor_user_id=admin.id,
        target_type="access_key",
        target_id=ak.id,
        ip_address=get_client_ip(request),
    )
    return {"status": "revoked"}


@router.get("/api-keys")
async def admin_list_api_keys(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey, User.username)
        .join(User, ApiKey.user_id == User.id)
        .order_by(desc(ApiKey.created_at))
    )
    return {
        "api_keys": [
            {
                "id": k.id,
                "user_id": k.user_id,
                "username": uname,
                "name": k.name,
                "masked_key": f"ryan-ai-************************{k.key_last4}",
                "total_requests": k.total_requests,
                "rate_limit_rpm": k.rate_limit_rpm,
                "is_revoked": k.is_revoked,
                "last_used_at": k.last_used_at,
                "created_at": k.created_at,
            }
            for k, uname in res.all()
        ]
    }


@router.post("/api-keys", status_code=status.HTTP_201_CREATED)
async def admin_create_api_key(
    body: AdminCreateApiKeyRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    user_res = await db.execute(select(User).where(User.id == body.user_id))
    target = user_res.scalar_one_or_none()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy người dùng."},
        )

    plaintext, prefix, last4, key_hash = generate_api_key()
    row = ApiKey(
        user_id=target.id,
        name=body.name.strip(),
        key_prefix=prefix,
        key_last4=last4,
        key_hash=key_hash,
        rate_limit_rpm=body.rate_limit_rpm,
        daily_request_limit=min(body.daily_request_limit, target.daily_request_limit),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    await record_audit_log(
        db,
        "admin.api_key_created",
        actor_user_id=admin.id,
        target_type="api_key",
        target_id=row.id,
        ip_address=get_client_ip(request),
        details={"user_id": target.id, "name": row.name},
    )
    return {
        "id": row.id,
        "plaintext_key": plaintext,
        "masked_key": f"ryan-ai-************************{last4}",
    }


@router.post("/api-keys/{key_id}/rotate")
async def admin_rotate_api_key(
    key_id: str,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ApiKey).where(ApiKey.id == key_id))
    row = res.scalar_one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy API Key."},
        )
    if row.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "revoked_api_key", "message": "Không thể rotate API Key đã thu hồi."},
        )

    plaintext, prefix, last4, key_hash = generate_api_key()
    row.key_prefix = prefix
    row.key_last4 = last4
    row.key_hash = key_hash
    await db.commit()
    await db.refresh(row)
    await record_audit_log(
        db,
        "admin.api_key_rotated",
        actor_user_id=admin.id,
        target_type="api_key",
        target_id=row.id,
        ip_address=get_client_ip(request),
    )
    return {
        "id": row.id,
        "plaintext_key": plaintext,
        "masked_key": f"ryan-ai-************************{last4}",
    }


@router.post("/api-keys/{key_id}/revoke")
async def admin_revoke_api_key(
    key_id: str,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ApiKey).where(ApiKey.id == key_id))
    k = res.scalar_one_or_none()
    if not k:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy API Key."},
        )
    k.is_revoked = True
    await db.commit()
    await record_audit_log(
        db,
        "admin.api_key_revoked",
        actor_user_id=admin.id,
        target_type="api_key",
        target_id=k.id,
        ip_address=get_client_ip(request),
    )
    return {"status": "revoked"}


@router.get("/jobs")
async def admin_list_jobs(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Job).order_by(desc(Job.created_at)).limit(50))
    return {
        "jobs": [
            {
                "id": j.id,
                "request_id": j.request_id,
                "user_id": j.user_id,
                "worker_id": j.worker_id,
                "model_id": j.model_id,
                "status": j.status,
                "input_tokens": j.input_tokens,
                "output_tokens": j.output_tokens,
                "image_count": j.image_count,
                "error_code": j.error_code,
                "error_message": j.error_message,
                "created_at": j.created_at,
                "completed_at": j.completed_at,
            }
            for j in res.scalars().all()
        ]
    }


@router.get("/audit-logs")
async def admin_audit_logs(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(AuditLog).order_by(desc(AuditLog.created_at)).limit(100)
    )
    return {
        "logs": [
            {
                "id": l.id,
                "actor_user_id": l.actor_user_id,
                "action": l.action,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "ip_address": l.ip_address,
                "details": l.details,
                "created_at": l.created_at,
            }
            for l in res.scalars().all()
        ]
    }


@router.get("/settings")
async def admin_get_settings(
    _: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(SystemSetting).where(SystemSetting.key == "platform")
    )
    row = res.scalar_one_or_none()
    return {
        "settings": row.value
        if row
        else {
            "maintenance_mode": False,
            "default_daily_request_limit": 500,
            "announcement": "",
        }
    }


@router.patch("/settings")
async def admin_update_settings(
    body: AdminSettingsUpdateRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(SystemSetting).where(SystemSetting.key == "platform")
    )
    row = res.scalar_one_or_none()
    current = (
        dict(row.value)
        if row and isinstance(row.value, dict)
        else {
            "maintenance_mode": False,
            "default_daily_request_limit": 500,
            "announcement": "",
        }
    )
    for k, v in body.model_dump(exclude_none=True).items():
        current[k] = v
    if row is None:
        row = SystemSetting(key="platform", value=current)
        db.add(row)
    else:
        row.value = current
    await db.commit()
    await record_audit_log(
        db,
        "admin.settings_updated",
        actor_user_id=admin.id,
        ip_address=get_client_ip(request),
        details=current,
    )
    return {"settings": current}
