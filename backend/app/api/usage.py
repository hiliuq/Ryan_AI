from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import get_current_user_from_session
from app.database import get_db
from app.models import ApiKey, UsageLog, User

router = APIRouter(prefix="/api/usage", tags=["usage"])


def _period_since(period: str) -> datetime:
    now = datetime.now(timezone.utc)
    if period == "day":
        return now - timedelta(days=1)
    if period == "week":
        return now - timedelta(days=7)
    return now - timedelta(days=30)


@router.get("/summary")
async def usage_summary(
    period: str = Query(default="week", pattern="^(day|week|month)$"),
    api_key_id: Optional[str] = Query(default=None),
    model_id: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    since = _period_since(period)
    filters = [UsageLog.user_id == user.id, UsageLog.created_at >= since]
    if api_key_id:
        filters.append(UsageLog.api_key_id == api_key_id)
    if model_id:
        filters.append(UsageLog.model_id == model_id)

    agg = (
        await db.execute(
            select(
                func.count(UsageLog.id).label("total_requests"),
                func.sum(case((UsageLog.success.is_(True), 1), else_=0)).label(
                    "successful_requests"
                ),
                func.sum(case((UsageLog.success.is_(False), 1), else_=0)).label(
                    "failed_requests"
                ),
                func.coalesce(func.sum(UsageLog.input_tokens), 0).label("input_tokens"),
                func.coalesce(func.sum(UsageLog.output_tokens), 0).label("output_tokens"),
                func.coalesce(func.sum(UsageLog.total_tokens), 0).label("total_tokens"),
                func.coalesce(func.avg(UsageLog.latency_ms), 0).label("avg_latency_ms"),
            ).where(*filters)
        )
    ).one()

    active_keys = (
        await db.scalar(
            select(func.count(ApiKey.id)).where(
                ApiKey.user_id == user.id, ApiKey.is_revoked.is_(False)
            )
        )
        or 0
    )

    return {
        "period": period,
        "total_requests": int(agg.total_requests or 0),
        "successful_requests": int(agg.successful_requests or 0),
        "failed_requests": int(agg.failed_requests or 0),
        "input_tokens": int(agg.input_tokens or 0),
        "output_tokens": int(agg.output_tokens or 0),
        "total_tokens": int(agg.total_tokens or 0),
        "avg_latency_ms": round(float(agg.avg_latency_ms or 0), 1),
        "active_api_keys": int(active_keys),
    }


@router.get("/history")
async def usage_history(
    period: str = Query(default="week", pattern="^(day|week|month)$"),
    api_key_id: Optional[str] = Query(default=None),
    model_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    since = _period_since(period)
    filters = [UsageLog.user_id == user.id, UsageLog.created_at >= since]
    if api_key_id:
        filters.append(UsageLog.api_key_id == api_key_id)
    if model_id:
        filters.append(UsageLog.model_id == model_id)

    res = await db.execute(
        select(UsageLog)
        .where(*filters)
        .order_by(desc(UsageLog.created_at))
        .limit(limit)
    )
    items = [
        {
            "id": r.id,
            "api_key_id": r.api_key_id,
            "model_id": r.model_id,
            "endpoint": r.endpoint,
            "status_code": r.status_code,
            "success": r.success,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "total_tokens": r.total_tokens,
            "image_count": r.image_count,
            "latency_ms": r.latency_ms,
            "error_code": r.error_code,
            "created_at": r.created_at,
        }
        for r in res.scalars().all()
    ]
    return {"items": items}
