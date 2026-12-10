import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import WebSocket
from sqlalchemy import select, update

from app.config import get_settings
from app.database import get_session_factory
from app.models import Job, Worker, utcnow

VALID_WORKER_STATES = {
    "OFFLINE",
    "CONNECTING",
    "LOADING",
    "READY",
    "BUSY",
    "ERROR",
    "DISCONNECTED",
    "QUOTA_EXHAUSTED",
}


@dataclass
class LiveWorker:
    worker_id: str
    websocket: WebSocket
    status: str = "CONNECTING"
    model_id: str = "qwen2.5-vl-3b"
    gpu_count: int = 0
    active_jobs: int = 0
    max_concurrent_jobs: int = 1
    gpu_info: Dict[str, Any] = field(default_factory=dict)
    capabilities: Dict[str, Any] = field(default_factory=dict)
    runtime_version: Optional[str] = None
    last_heartbeat: datetime = field(default_factory=utcnow)
    last_error: Optional[str] = None


class WorkerManager:
    """Coordinates live Kaggle GPU Worker WebSocket connections and job streaming."""

    def __init__(self) -> None:
        self._workers: Dict[str, LiveWorker] = {}
        self._job_queues: Dict[str, asyncio.Queue[Dict[str, Any]]] = {}
        self._job_to_worker: Dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def register_worker(
        self,
        worker_id: str,
        websocket: WebSocket,
        hello: Dict[str, Any],
    ) -> LiveWorker:
        status = str(hello.get("status") or "LOADING").upper()
        if status not in VALID_WORKER_STATES:
            status = "LOADING"
        gpu_info = hello.get("gpu_info") or {}
        gpu_count = int(hello.get("gpu_count") or gpu_info.get("count") or 0)
        model_id = str(hello.get("model") or hello.get("model_id") or "qwen2.5-vl-3b")
        max_conc = max(1, int(hello.get("max_concurrent_jobs") or 1))
        capabilities = hello.get("capabilities") or {"vision": True, "streaming": True}
        runtime_version = str(hello.get("runtime_version") or "unknown")

        live = LiveWorker(
            worker_id=worker_id,
            websocket=websocket,
            status=status,
            model_id=model_id,
            gpu_count=gpu_count,
            active_jobs=int(hello.get("active_jobs") or 0),
            max_concurrent_jobs=max_conc,
            gpu_info=gpu_info,
            capabilities=capabilities,
            runtime_version=runtime_version,
            last_heartbeat=utcnow(),
        )
        async with self._lock:
            self._workers[worker_id] = live

        await self._upsert_worker_db(live, connected=True)
        return live

    async def _upsert_worker_db(
        self, live: LiveWorker, connected: bool = False
    ) -> None:
        factory = get_session_factory()
        async with factory() as db:
            res = await db.execute(
                select(Worker).where(Worker.worker_id == live.worker_id)
            )
            row = res.scalar_one_or_none()
            now = utcnow()
            if row is None:
                row = Worker(
                    worker_id=live.worker_id,
                    status=live.status,
                    model_id=live.model_id,
                    gpu_info=live.gpu_info,
                    gpu_count=live.gpu_count,
                    runtime_version=live.runtime_version,
                    capabilities=live.capabilities,
                    active_jobs=live.active_jobs,
                    max_concurrent_jobs=live.max_concurrent_jobs,
                    last_error=live.last_error,
                    last_heartbeat_at=now,
                    connected_at=now,
                )
                db.add(row)
            else:
                row.status = live.status
                row.model_id = live.model_id
                row.gpu_info = live.gpu_info
                row.gpu_count = live.gpu_count
                row.runtime_version = live.runtime_version
                row.capabilities = live.capabilities
                row.active_jobs = live.active_jobs
                row.max_concurrent_jobs = live.max_concurrent_jobs
                row.last_error = live.last_error
                row.last_heartbeat_at = now
                if connected:
                    row.connected_at = now
            await db.commit()

    async def update_heartbeat(self, worker_id: str, data: Dict[str, Any]) -> None:
        async with self._lock:
            live = self._workers.get(worker_id)
            if not live:
                return
            status = str(data.get("status") or live.status).upper()
            if status in VALID_WORKER_STATES:
                live.status = status
            if "gpu_count" in data:
                live.gpu_count = int(data["gpu_count"])
            if "active_jobs" in data:
                live.active_jobs = int(data["active_jobs"])
            if "gpu_info" in data and isinstance(data["gpu_info"], dict):
                live.gpu_info = data["gpu_info"]
            if "error" in data:
                live.last_error = data["error"]
            live.last_heartbeat = utcnow()
            uptime_seconds = int(data.get("uptime_seconds") or 0)

        factory = get_session_factory()
        async with factory() as db:
            await db.execute(
                update(Worker)
                .where(Worker.worker_id == worker_id)
                .values(
                    status=live.status,
                    gpu_count=live.gpu_count,
                    active_jobs=live.active_jobs,
                    gpu_info=live.gpu_info,
                    last_error=live.last_error,
                    uptime_seconds=uptime_seconds,
                    last_heartbeat_at=live.last_heartbeat,
                )
            )
            await db.commit()

    async def disconnect_worker(
        self, worker_id: str, reason: str = "DISCONNECTED", error_msg: Optional[str] = None
    ) -> None:
        final_status = reason if reason in VALID_WORKER_STATES else "OFFLINE"
        interrupted_jobs: list[str] = []
        async with self._lock:
            self._workers.pop(worker_id, None)
            for jid, wid in list(self._job_to_worker.items()):
                if wid == worker_id:
                    interrupted_jobs.append(jid)
                    self._job_to_worker.pop(jid, None)
            queues = [self._job_queues.get(jid) for jid in interrupted_jobs]

        for q in queues:
            if q is not None:
                await q.put(
                    {
                        "type": "error",
                        "code": "worker_offline",
                        "message": error_msg or "Kaggle GPU Worker đã ngắt kết nối giữa chừng.",
                    }
                )

        factory = get_session_factory()
        async with factory() as db:
            await db.execute(
                update(Worker)
                .where(Worker.worker_id == worker_id)
                .values(
                    status=final_status,
                    active_jobs=0,
                    last_error=error_msg,
                    updated_at=utcnow(),
                )
            )
            if interrupted_jobs:
                await db.execute(
                    update(Job)
                    .where(Job.id.in_(interrupted_jobs))
                    .values(
                        status="INTERRUPTED",
                        error_code="worker_offline",
                        error_message=error_msg
                        or "Worker mất kết nối khi đang xử lý job.",
                        completed_at=utcnow(),
                    )
                )
            await db.commit()

    async def get_availability(self) -> Tuple[Optional[LiveWorker], str]:
        """Return (ready_worker, cluster_state) for clear client error reporting."""
        async with self._lock:
            for w in self._workers.values():
                if w.status == "READY" and w.active_jobs < w.max_concurrent_jobs:
                    return w, "READY"
            for w in self._workers.values():
                if w.status == "BUSY" or (
                    w.status == "READY" and w.active_jobs >= w.max_concurrent_jobs
                ):
                    return None, "BUSY"
            for w in self._workers.values():
                if w.status == "LOADING":
                    return None, "LOADING"
            for w in self._workers.values():
                if w.status == "QUOTA_EXHAUSTED":
                    return None, "QUOTA_EXHAUSTED"
            for w in self._workers.values():
                if w.status == "ERROR":
                    return None, "ERROR"
        return None, "OFFLINE"

    async def register_job_stream(self, job_id: str) -> asyncio.Queue[Dict[str, Any]]:
        q: asyncio.Queue[Dict[str, Any]] = asyncio.Queue()
        async with self._lock:
            self._job_queues[job_id] = q
        return q

    async def cleanup_job_stream(self, job_id: str) -> None:
        async with self._lock:
            self._job_queues.pop(job_id, None)
            self._job_to_worker.pop(job_id, None)

    async def dispatch_job(
        self,
        worker: LiveWorker,
        job_id: str,
        payload: Dict[str, Any],
    ) -> None:
        async with self._lock:
            live = self._workers.get(worker.worker_id)
            if not live or live.status != "READY":
                raise RuntimeError("Worker no longer READY")
            live.active_jobs += 1
            if live.active_jobs >= live.max_concurrent_jobs:
                live.status = "BUSY"
            self._job_to_worker[job_id] = live.worker_id

        await live.websocket.send_json({"type": "execute_job", "job_id": job_id, **payload})

    async def cancel_job(self, job_id: str) -> bool:
        async with self._lock:
            worker_id = self._job_to_worker.get(job_id)
            live = self._workers.get(worker_id) if worker_id else None
            q = self._job_queues.get(job_id)
        if live:
            try:
                await live.websocket.send_json({"type": "cancel_job", "job_id": job_id})
            except Exception:
                pass
        if q:
            await q.put(
                {
                    "type": "cancelled",
                    "code": "cancelled",
                    "message": "Người dùng đã dừng quá trình tạo phản hồi.",
                }
            )
        return live is not None

    async def handle_worker_message(self, worker_id: str, msg: Dict[str, Any]) -> None:
        msg_type = msg.get("type")
        if msg_type == "heartbeat":
            await self.update_heartbeat(worker_id, msg)
            return

        job_id = str(msg.get("job_id") or "")
        if not job_id:
            return

        async with self._lock:
            q = self._job_queues.get(job_id)
            live = self._workers.get(worker_id)

        if msg_type == "job_started":
            factory = get_session_factory()
            async with factory() as db:
                await db.execute(
                    update(Job)
                    .where(Job.id == job_id)
                    .values(status="RUNNING", started_at=utcnow())
                )
                await db.commit()
            return

        if msg_type == "job_chunk":
            if q:
                await q.put({"type": "chunk", "delta": msg.get("delta", "")})
            return

        if msg_type in {"job_complete", "job_error", "job_cancelled"}:
            if live:
                async with self._lock:
                    live.active_jobs = max(0, live.active_jobs - 1)
                    if live.status == "BUSY" and live.active_jobs < live.max_concurrent_jobs:
                        live.status = "READY"
                    self._job_to_worker.pop(job_id, None)

            if q:
                if msg_type == "job_complete":
                    await q.put(
                        {
                            "type": "complete",
                            "text": msg.get("text", ""),
                            "input_tokens": int(msg.get("input_tokens") or 0),
                            "output_tokens": int(msg.get("output_tokens") or 0),
                            "image_count": int(msg.get("image_count") or 0),
                            "token_estimation_note": msg.get("token_estimation_note"),
                            "latency_ms": int(msg.get("latency_ms") or 0),
                        }
                    )
                elif msg_type == "job_cancelled":
                    await q.put(
                        {
                            "type": "cancelled",
                            "code": "cancelled",
                            "message": "Inference đã được hủy.",
                        }
                    )
                else:
                    await q.put(
                        {
                            "type": "error",
                            "code": str(msg.get("code") or "inference_error"),
                            "message": str(
                                msg.get("message") or "Lỗi suy luận trên GPU Worker."
                            ),
                        }
                    )

    async def reap_stale_workers_loop(self) -> None:
        settings = get_settings()
        while True:
            try:
                await asyncio.sleep(15)
                cutoff = datetime.now(timezone.utc) - timedelta(
                    seconds=settings.WORKER_HEARTBEAT_TIMEOUT_SECONDS
                )
                stale_ids: list[str] = []
                async with self._lock:
                    for wid, w in self._workers.items():
                        hb = w.last_heartbeat
                        if hb.tzinfo is None:
                            hb = hb.replace(tzinfo=timezone.utc)
                        if hb < cutoff:
                            stale_ids.append(wid)
                for wid in stale_ids:
                    await self.disconnect_worker(
                        wid,
                        reason="OFFLINE",
                        error_msg="Heartbeat timeout — Worker không phản hồi.",
                    )
                # Also mark any orphaned DB workers as OFFLINE if not in memory
                async with self._lock:
                    live_ids = list(self._workers.keys())
                factory = get_session_factory()
                async with factory() as db:
                    stmt = (
                        update(Worker)
                        .where(
                            Worker.status.notin_(["OFFLINE", "DISCONNECTED", "QUOTA_EXHAUSTED"]),
                            Worker.last_heartbeat_at < cutoff,
                        )
                        .values(status="OFFLINE", active_jobs=0)
                    )
                    if live_ids:
                        stmt = stmt.where(Worker.worker_id.notin_(live_ids))
                    await db.execute(stmt)
                    await db.commit()
            except asyncio.CancelledError:
                break
            except Exception:
                continue

    def snapshot(self) -> list[Dict[str, Any]]:
        return [
            {
                "worker_id": w.worker_id,
                "status": w.status,
                "model_id": w.model_id,
                "gpu_count": w.gpu_count,
                "active_jobs": w.active_jobs,
                "max_concurrent_jobs": w.max_concurrent_jobs,
                "last_heartbeat_at": w.last_heartbeat.isoformat(),
            }
            for w in self._workers.values()
        ]


worker_manager = WorkerManager()
