from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import get_current_user_from_session, verify_csrf
from app.core.security import generate_api_key, get_client_ip
from app.database import get_db
from app.models import ApiKey, User
from app.schemas.platform import ApiKeyCreateRequest, ApiKeyUpdateRequest
from app.services.audit import record_audit_log

router = APIRouter(prefix="/api/keys", tags=["api-keys"])


def _serialize_key(k: ApiKey) -> dict:
    return {
        "id": k.id,
        "name": k.name,
        "masked_key": f"ryan-ai-************************{k.key_last4}",
        "key_prefix": k.key_prefix,
        "key_last4": k.key_last4,
        "scopes": k.scopes,
        "rate_limit_rpm": k.rate_limit_rpm,
        "daily_request_limit": k.daily_request_limit,
        "total_requests": k.total_requests,
        "is_revoked": k.is_revoked,
        "expires_at": k.expires_at,
        "last_used_at": k.last_used_at,
        "created_at": k.created_at,
    }


@router.get("")
async def list_api_keys(
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey)
        .where(ApiKey.user_id == user.id)
        .order_by(desc(ApiKey.created_at))
    )
    return {"keys": [_serialize_key(k) for k in res.scalars().all()]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: ApiKeyCreateRequest,
    request: Request,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    plaintext, prefix, last4, key_hash = generate_api_key()
    row = ApiKey(
        user_id=user.id,
        name=body.name.strip(),
        key_prefix=prefix,
        key_last4=last4,
        key_hash=key_hash,
        rate_limit_rpm=body.rate_limit_rpm,
        daily_request_limit=min(body.daily_request_limit, user.daily_request_limit),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    await record_audit_log(
        db,
        "api_key.created",
        actor_user_id=user.id,
        target_type="api_key",
        target_id=row.id,
        ip_address=get_client_ip(request),
        details={"name": row.name},
    )

    return {
        "key": _serialize_key(row),
        "plaintext_key": plaintext,
        "warning": "API Key chỉ hiển thị đầy đủ một lần duy nhất. Hãy lưu lại ngay.",
    }


@router.patch("/{key_id}")
async def update_api_key(
    key_id: str,
    body: ApiKeyUpdateRequest,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id)
    )
    row = res.scalar_one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy API Key."},
        )
    if body.name is not None:
        row.name = body.name.strip()
    if body.rate_limit_rpm is not None:
        row.rate_limit_rpm = body.rate_limit_rpm
    if body.daily_request_limit is not None:
        row.daily_request_limit = min(body.daily_request_limit, user.daily_request_limit)
    await db.commit()
    await db.refresh(row)
    return {"key": _serialize_key(row)}


@router.post("/{key_id}/rotate")
async def rotate_api_key(
    key_id: str,
    request: Request,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id)
    )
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
        "api_key.rotated",
        actor_user_id=user.id,
        target_type="api_key",
        target_id=row.id,
        ip_address=get_client_ip(request),
    )

    return {
        "key": _serialize_key(row),
        "plaintext_key": plaintext,
    }


@router.post("/{key_id}/revoke")
async def revoke_api_key(
    key_id: str,
    request: Request,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id)
    )
    row = res.scalar_one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy API Key."},
        )
    row.is_revoked = True
    await db.commit()

    await record_audit_log(
        db,
        "api_key.revoked",
        actor_user_id=user.id,
        target_type="api_key",
        target_id=row.id,
        ip_address=get_client_ip(request),
    )
    return {"status": "revoked", "id": row.id}
