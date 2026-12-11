import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import validate_image_url
from app.database import get_session_factory
from app.models import Job, SystemSetting, UsageLog, User, utcnow
from app.services.worker_manager import worker_manager

SUPPORTED_MODELS = {
    "qwen2.5-vl-3b",
    "Qwen/Qwen2.5-VL-3B-Instruct",
    "qwen2.5-vl-7b-abliterated",
    "huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated",
}


def normalize_model_id(model: str) -> str:
    m = (model or "").strip()
    if m in {"qwen2.5-vl-3b", "Qwen/Qwen2.5-VL-3B-Instruct"}:
        return "qwen2.5-vl-3b"
    if m in {
        "qwen2.5-vl-7b-abliterated",
        "huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated",
    }:
        return "qwen2.5-vl-7b-abliterated"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "unsupported_model",
            "message": (
                f"Model '{model}' không được hỗ trợ. Chỉ hỗ trợ: "
                "qwen2.5-vl-3b, qwen2.5-vl-7b-abliterated."
            ),
        },
    )


def validate_and_prepare_messages(
    messages: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    settings = get_settings()
    image_count = 0
    prepared: List[Dict[str, Any]] = []

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role not in {"system", "user", "assistant"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "invalid_request", "message": "Role tin nhắn không hợp lệ."},
            )
        if isinstance(content, str):
            prepared.append({"role": role, "content": content})
        elif isinstance(content, list):
            parts: List[Dict[str, Any]] = []
            for part in content:
                ptype = part.get("type")
                if ptype == "text":
                    parts.append({"type": "text", "text": str(part.get("text") or "")})
                elif ptype == "image_url":
                    image_count += 1
                    if image_count > settings.MAX_IMAGES_PER_REQUEST:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail={
                                "code": "invalid_image",
                                "message": f"Tối đa {settings.MAX_IMAGES_PER_REQUEST} ảnh trong một yêu cầu.",
                            },
                        )
                    img_obj = part.get("image_url") or {}
                    safe_url = validate_image_url(str(img_obj.get("url") or ""))
                    parts.append(
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": safe_url,
                                "detail": img_obj.get("detail") or "auto",
                            },
                        }
                    )
                else:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "code": "invalid_request",
                            "message": f"Loại nội dung không được hỗ trợ: {ptype}",
                        },
                    )
            prepared.append({"role": role, "content": parts})
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "invalid_request", "message": "Nội dung tin nhắn không hợp lệ."},
            )

    return prepared, image_count


def _redacted_payload_summary(
    model_id: str, messages: List[Dict[str, Any]], image_count: int
) -> Dict[str, Any]:
    return {
        "model": model_id,
        "message_count": len(messages),
        "image_count": image_count,
    }


async def check_maintenance_mode(db: AsyncSession) -> None:
    res = await db.execute(
        select(SystemSetting).where(SystemSetting.key == "platform")
    )
    row = res.scalar_one_or_none()
    if row and isinstance(row.value, dict) and row.value.get("maintenance_mode"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "maintenance_mode",
                "message": "Hệ thống đang tạm bảo trì. Vui lòng thử lại sau.",
            },
        )


async def acquire_ready_worker_or_raise():
    worker, state = await worker_manager.get_availability()
    if worker is not None:
        return worker
    if state == "BUSY":
        # Wait briefly in case a single-concurrency job is about to finish
        for _ in range(10):
            await asyncio.sleep(0.5)
            worker, state = await worker_manager.get_availability()
            if worker is not None:
                return worker
            if state not in {"BUSY", "READY"}:
                break
    if state == "LOADING":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "model_loading",
                "message": "Model Qwen2.5-VL-7B đang được tải trên Kaggle GPU. Vui lòng chờ giây lát.",
            },
        )
    if state == "QUOTA_EXHAUSTED":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "quota_exhausted",
                "message": "Kaggle GPU đã hết quota phiên hiện tại. Quản trị viên cần khởi động lại phiên GPU.",
            },
        )
    if state == "BUSY":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "queue_timeout",
                "message": "GPU Worker đang bận xử lý yêu cầu khác. Vui lòng thử lại sau.",
            },
        )
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "code": "worker_offline",
            "message": "Kaggle GPU Worker hiện đang OFFLINE. Không thể xử lý suy luận.",
        },
    )


async def create_and_dispatch_job(
    db: AsyncSession,
    user: User,
    model_id: str,
    messages: List[Dict[str, Any]],
    image_count: int,
    temperature: float,
    top_p: float,
    max_tokens: int,
    stream: bool,
    stop: Optional[Any] = None,
    api_key_id: Optional[str] = None,
    request_id: Optional[str] = None,
) -> Tuple[Job, asyncio.Queue[Dict[str, Any]]]:
    settings = get_settings()
    await check_maintenance_mode(db)

    dedup_id = request_id or str(uuid.uuid4())
    existing = await db.execute(select(Job).where(Job.request_id == dedup_id))
    if existing.scalar_one_or_none() is not None:
        dedup_id = f"{dedup_id}:{uuid.uuid4().hex[:8]}"

    worker = await acquire_ready_worker_or_raise()

    job = Job(
        request_id=dedup_id,
        user_id=user.id,
        api_key_id=api_key_id,
        worker_id=worker.worker_id,
        model_id=model_id,
        status="LEASED",
        payload=_redacted_payload_summary(model_id, messages, image_count),
        stream=stream,
        image_count=image_count,
        lease_expires_at=datetime.now(timezone.utc)
        + timedelta(seconds=settings.JOB_TIMEOUT_SECONDS),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    queue = await worker_manager.register_job_stream(job.id)
    try:
        await worker_manager.dispatch_job(
            worker,
            job.id,
            {
                "model": model_id,
                "messages": messages,
                "temperature": temperature,
                "top_p": top_p,
                "max_tokens": max_tokens,
                "stream": stream,
                "stop": stop,
            },
        )
    except Exception as exc:
        await worker_manager.cleanup_job_stream(job.id)
        job.status = "FAILED"
        job.error_code = "worker_offline"
        job.error_message = str(exc)
        job.completed_at = utcnow()
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "worker_offline",
                "message": "Không thể gửi yêu cầu tới Kaggle GPU Worker.",
            },
        )

    return job, queue


async def finalize_job_and_usage(
    job_id: str,
    user_id: str,
    api_key_id: Optional[str],
    model_id: str,
    endpoint: str,
    status_label: str,
    status_code: int,
    text: Optional[str],
    input_tokens: int,
    output_tokens: int,
    image_count: int,
    latency_ms: int,
    token_estimation_note: Optional[str] = None,
    error_code: Optional[str] = None,
    error_message: Optional[str] = None,
) -> None:
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(select(Job).where(Job.id == job_id))
        job = res.scalar_one_or_none()
        if job:
            job.status = status_label
            job.result_text = text
            job.input_tokens = input_tokens
            job.output_tokens = output_tokens
            job.image_count = image_count
            job.token_estimation_note = token_estimation_note
            job.error_code = error_code
            job.error_message = error_message
            job.completed_at = utcnow()

        db.add(
            UsageLog(
                user_id=user_id,
                api_key_id=api_key_id,
                job_id=job_id,
                model_id=model_id,
                endpoint=endpoint,
                status_code=status_code,
                success=(status_label == "COMPLETED"),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
                image_count=image_count,
                latency_ms=latency_ms,
                error_code=error_code,
            )
        )
        await db.commit()


async def run_job_non_streaming(
    job: Job,
    queue: asyncio.Queue[Dict[str, Any]],
    endpoint: str,
) -> Dict[str, Any]:
    settings = get_settings()
    t0 = time.monotonic()
    chunks: List[str] = []
    try:
        while True:
            remaining = settings.JOB_TIMEOUT_SECONDS - (time.monotonic() - t0)
            if remaining <= 0:
                await worker_manager.cancel_job(job.id)
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    endpoint,
                    "TIMEOUT",
                    504,
                    None,
                    0,
                    0,
                    job.image_count,
                    int((time.monotonic() - t0) * 1000),
                    error_code="queue_timeout",
                    error_message="Quá thời gian chờ suy luận từ GPU Worker.",
                )
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail={
                        "code": "queue_timeout",
                        "message": "Yêu cầu suy luận đã hết thời gian chờ.",
                    },
                )

            event = await asyncio.wait_for(queue.get(), timeout=remaining)
            etype = event.get("type")
            if etype == "chunk":
                chunks.append(str(event.get("delta") or ""))
            elif etype == "complete":
                text = str(event.get("text") or "".join(chunks))
                in_tok = int(event.get("input_tokens") or 0)
                out_tok = int(event.get("output_tokens") or 0)
                latency_ms = int(event.get("latency_ms") or ((time.monotonic() - t0) * 1000))
                note = event.get("token_estimation_note")
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    endpoint,
                    "COMPLETED",
                    200,
                    text,
                    in_tok,
                    out_tok,
                    job.image_count,
                    latency_ms,
                    token_estimation_note=note,
                )
                return {
                    "text": text,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "image_count": job.image_count,
                    "token_estimation_note": note,
                    "latency_ms": latency_ms,
                }
            elif etype in {"error", "cancelled"}:
                code = str(event.get("code") or "inference_error")
                msg = str(event.get("message") or "Lỗi suy luận.")
                http_code = 503 if code == "worker_offline" else 500
                status_label = "CANCELLED" if etype == "cancelled" else "FAILED"
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    endpoint,
                    status_label,
                    http_code,
                    None,
                    0,
                    0,
                    job.image_count,
                    int((time.monotonic() - t0) * 1000),
                    error_code=code,
                    error_message=msg,
                )
                raise HTTPException(
                    status_code=http_code,
                    detail={"code": code, "message": msg},
                )
    except asyncio.TimeoutError:
        await worker_manager.cancel_job(job.id)
        await finalize_job_and_usage(
            job.id,
            job.user_id,
            job.api_key_id,
            job.model_id,
            endpoint,
            "TIMEOUT",
            504,
            None,
            0,
            0,
            job.image_count,
            int((time.monotonic() - t0) * 1000),
            error_code="queue_timeout",
            error_message="Timeout chờ suy luận.",
        )
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={"code": "queue_timeout", "message": "Timeout chờ suy luận."},
        )
    finally:
        await worker_manager.cleanup_job_stream(job.id)


async def stream_openai_sse(
    job: Job,
    queue: asyncio.Queue[Dict[str, Any]],
    completion_id: str,
    created_ts: int,
) -> AsyncGenerator[str, None]:
    settings = get_settings()
    t0 = time.monotonic()
    chunks: List[str] = []
    sent_role = False

    try:
        while True:
            remaining = settings.JOB_TIMEOUT_SECONDS - (time.monotonic() - t0)
            if remaining <= 0:
                await worker_manager.cancel_job(job.id)
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    "/v1/chat/completions",
                    "TIMEOUT",
                    504,
                    "".join(chunks) or None,
                    0,
                    0,
                    job.image_count,
                    int((time.monotonic() - t0) * 1000),
                    error_code="queue_timeout",
                    error_message="Quá thời gian chờ suy luận.",
                )
                err_payload = {
                    "error": {
                        "message": "Quá thời gian chờ suy luận.",
                        "type": "timeout_error",
                        "code": "queue_timeout",
                    }
                }
                yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                return

            event = await asyncio.wait_for(queue.get(), timeout=remaining)
            etype = event.get("type")
            if etype == "chunk":
                delta = str(event.get("delta") or "")
                chunks.append(delta)
                delta_obj: Dict[str, Any] = {"content": delta}
                if not sent_role:
                    delta_obj["role"] = "assistant"
                    sent_role = True
                chunk_payload = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": job.model_id,
                    "choices": [
                        {
                            "index": 0,
                            "delta": delta_obj,
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk_payload, ensure_ascii=False)}\n\n"
            elif etype == "complete":
                text = str(event.get("text") or "".join(chunks))
                in_tok = int(event.get("input_tokens") or 0)
                out_tok = int(event.get("output_tokens") or 0)
                latency_ms = int(event.get("latency_ms") or ((time.monotonic() - t0) * 1000))
                note = event.get("token_estimation_note")
                if not sent_role and text:
                    chunk_payload = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": job.model_id,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": text},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk_payload, ensure_ascii=False)}\n\n"

                finish_payload = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": job.model_id,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    "usage": {
                        "prompt_tokens": in_tok,
                        "completion_tokens": out_tok,
                        "total_tokens": in_tok + out_tok,
                    },
                }
                yield f"data: {json.dumps(finish_payload, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    "/v1/chat/completions",
                    "COMPLETED",
                    200,
                    text,
                    in_tok,
                    out_tok,
                    job.image_count,
                    latency_ms,
                    token_estimation_note=note,
                )
                return
            elif etype in {"error", "cancelled"}:
                code = str(event.get("code") or "inference_error")
                msg = str(event.get("message") or "Lỗi suy luận.")
                status_label = "CANCELLED" if etype == "cancelled" else "FAILED"
                await finalize_job_and_usage(
                    job.id,
                    job.user_id,
                    job.api_key_id,
                    job.model_id,
                    "/v1/chat/completions",
                    status_label,
                    503 if code == "worker_offline" else 500,
                    "".join(chunks) or None,
                    0,
                    0,
                    job.image_count,
                    int((time.monotonic() - t0) * 1000),
                    error_code=code,
                    error_message=msg,
                )
                err_payload = {
                    "error": {
                        "message": msg,
                        "type": "server_error",
                        "code": code,
                    }
                }
                yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                return
    except asyncio.TimeoutError:
        await worker_manager.cancel_job(job.id)
        await finalize_job_and_usage(
            job.id,
            job.user_id,
            job.api_key_id,
            job.model_id,
            "/v1/chat/completions",
            "TIMEOUT",
            504,
            "".join(chunks) or None,
            0,
            0,
            job.image_count,
            int((time.monotonic() - t0) * 1000),
            error_code="queue_timeout",
            error_message="Timeout chờ suy luận.",
        )
        yield f"data: {json.dumps({'error': {'message': 'Timeout chờ suy luận.', 'code': 'queue_timeout'}})}\n\n"
        yield "data: [DONE]\n\n"
    finally:
        await worker_manager.cleanup_job_stream(job.id)
