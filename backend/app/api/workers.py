from typing import Optional

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import get_current_user_from_session
from app.core.security import verify_worker_token
from app.database import get_db
from app.models import User, Worker
from app.services.worker_manager import worker_manager

router = APIRouter(tags=["workers"])


def _extract_ws_token(websocket: WebSocket, hello_payload: dict) -> Optional[str]:
    hdr = websocket.headers.get("x-worker-token")
    if hdr:
        return hdr.strip()
    auth = websocket.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip()
    token = hello_payload.get("worker_token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    return None


@router.websocket("/internal/worker/connect")
async def worker_connect(websocket: WebSocket):
    await websocket.accept()
    worker_id: Optional[str] = None
    try:
        hello = await websocket.receive_json()
        if not isinstance(hello, dict) or hello.get("type") not in {"hello", "register", None}:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        token = _extract_ws_token(websocket, hello)
        if not token or not verify_worker_token(token):
            await websocket.send_json(
                {"type": "error", "code": "unauthorized", "message": "Invalid worker token."}
            )
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        worker_id = str(hello.get("worker_id") or "").strip()
        if not worker_id or len(worker_id) > 128:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        await worker_manager.register_worker(worker_id, websocket, hello)
        await websocket.send_json({"type": "welcome", "worker_id": worker_id})

        while True:
            msg = await websocket.receive_json()
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            await worker_manager.handle_worker_message(worker_id, msg)
    except WebSocketDisconnect:
        if worker_id:
            await worker_manager.disconnect_worker(
                worker_id, reason="DISCONNECTED", error_msg="Worker closed WebSocket."
            )
    except Exception:
        if worker_id:
            await worker_manager.disconnect_worker(
                worker_id, reason="DISCONNECTED", error_msg="Worker connection error."
            )


@router.get("/api/workers/status")
async def get_public_worker_status(
    _: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    _, cluster_state = await worker_manager.get_availability()
    res = await db.execute(select(Worker).order_by(desc(Worker.updated_at)).limit(10))
    workers = [
        {
            "worker_id": w.worker_id,
            "status": w.status,
            "model_id": w.model_id,
            "gpu_count": w.gpu_count,
            "active_jobs": w.active_jobs,
            "max_concurrent_jobs": w.max_concurrent_jobs,
            "last_heartbeat_at": w.last_heartbeat_at,
        }
        for w in res.scalars().all()
    ]
    return {
        "cluster_status": cluster_state,
        "workers": workers,
    }
