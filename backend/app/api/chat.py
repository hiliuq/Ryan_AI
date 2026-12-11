import asyncio
import json
import time
import uuid
from typing import Any, AsyncGenerator, Dict, List

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.permissions import (
    AuthPrincipal,
    _enforce_daily_quotas,
    get_api_key_principal,
    get_current_user_from_session,
    verify_csrf,
)
from app.core.rate_limit import rate_limiter
from app.database import get_db, get_session_factory
from app.models import Conversation, Message, User, utcnow
from app.schemas.openai import ChatCompletionRequest, ModelCard, ModelListResponse
from app.schemas.platform import (
    ConversationCreateRequest,
    ConversationRenameRequest,
    WebChatSendRequest,
)
from app.services.inference import (
    create_and_dispatch_job,
    finalize_job_and_usage,
    normalize_model_id,
    run_job_non_streaming,
    stream_openai_sse,
    validate_and_prepare_messages,
)
from app.services.worker_manager import worker_manager

router = APIRouter(tags=["chat"])


@router.get("/v1/models", response_model=ModelListResponse)
async def list_models(
    _: AuthPrincipal = Depends(get_api_key_principal),
):
    return ModelListResponse(
        data=[
            ModelCard(
                id="qwen2.5-vl-3b",
                owned_by="Ryan_AI",
                capabilities={"vision": True, "streaming": True, "max_context": 8192},
            ),
            ModelCard(
                id="qwen2.5-vl-7b-abliterated",
                owned_by="Ryan_AI",
                capabilities={"vision": True, "streaming": True, "max_context": 8192},
            ),
        ]
    )


@router.post("/v1/chat/completions")
async def openai_chat_completions(
    body: ChatCompletionRequest,
    principal: AuthPrincipal = Depends(get_api_key_principal),
    x_request_id: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    model_id = normalize_model_id(body.model)
    raw_messages = [m.model_dump(exclude_none=True) for m in body.messages]
    prepared_messages, image_count = validate_and_prepare_messages(raw_messages)

    job, queue = await create_and_dispatch_job(
        db=db,
        user=principal.user,
        model_id=model_id,
        messages=prepared_messages,
        image_count=image_count,
        temperature=body.temperature if body.temperature is not None else 0.7,
        top_p=body.top_p if body.top_p is not None else 0.8,
        max_tokens=body.max_tokens if body.max_tokens is not None else 2048,
        stream=body.stream,
        stop=body.stop,
        api_key_id=principal.api_key.id if principal.api_key else None,
        request_id=x_request_id,
    )

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created_ts = int(time.time())

    if body.stream:
        return StreamingResponse(
            stream_openai_sse(job, queue, completion_id, created_ts),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    result = await run_job_non_streaming(job, queue, "/v1/chat/completions")
    return JSONResponse(
        content={
            "id": completion_id,
            "object": "chat.completion",
            "created": created_ts,
            "model": model_id,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": result["text"],
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": result["input_tokens"],
                "completion_tokens": result["output_tokens"],
                "total_tokens": result["input_tokens"] + result["output_tokens"],
            },
        }
    )


# === Web Chat Endpoints ===


@router.get("/api/conversations")
async def list_conversations(
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(desc(Conversation.updated_at))
        .limit(100)
    )
    return {
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "model_id": c.model_id,
                "created_at": c.created_at,
                "updated_at": c.updated_at,
            }
            for c in res.scalars().all()
        ]
    }


@router.post("/api/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreateRequest,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    model_id = normalize_model_id(body.model_id)
    conv = Conversation(
        user_id=user.id,
        title=(body.title or "Phiên trò chuyện mới").strip(),
        model_id=model_id,
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return {
        "conversation": {
            "id": conv.id,
            "title": conv.title,
            "model_id": conv.model_id,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
        }
    }


@router.patch("/api/conversations/{conv_id}")
async def rename_conversation(
    conv_id: str,
    body: ConversationRenameRequest,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id, Conversation.user_id == user.id
        )
    )
    conv = res.scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy cuộc trò chuyện."},
        )
    conv.title = body.title.strip()
    await db.commit()
    return {"id": conv.id, "title": conv.title}


@router.delete("/api/conversations/{conv_id}")
async def delete_conversation(
    conv_id: str,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id, Conversation.user_id == user.id
        )
    )
    conv = res.scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy cuộc trò chuyện."},
        )
    await db.delete(conv)
    await db.commit()
    return {"status": "deleted"}


@router.get("/api/conversations/{conv_id}/messages")
async def get_conversation_messages(
    conv_id: str,
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    conv_res = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id, Conversation.user_id == user.id
        )
    )
    if not conv_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy cuộc trò chuyện."},
        )
    msg_res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv_id, Message.user_id == user.id)
        .order_by(Message.created_at)
    )
    return {
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "model_id": m.model_id,
                "input_tokens": m.input_tokens,
                "output_tokens": m.output_tokens,
                "latency_ms": m.latency_ms,
                "status": m.status,
                "error_message": m.error_message,
                "created_at": m.created_at,
            }
            for m in msg_res.scalars().all()
        ]
    }


def _extract_title_preview(content: Any) -> str:
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        texts = [p.get("text", "") for p in content if p.get("type") == "text"]
        text = " ".join(texts).strip() or "Phân tích hình ảnh"
    else:
        text = "Phiên trò chuyện mới"
    return (text[:56] + "...") if len(text) > 56 else (text or "Phiên trò chuyện mới")


@router.post("/api/chat/send")
async def web_chat_send(
    body: WebChatSendRequest,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
    db: AsyncSession = Depends(get_db),
):
    await rate_limiter.check_and_consume(f"webuser:{user.id}", 30)
    await _enforce_daily_quotas(db, user, None)

    model_id = normalize_model_id(body.model)
    conv_res = await db.execute(
        select(Conversation).where(
            Conversation.id == body.conversation_id, Conversation.user_id == user.id
        )
    )
    conv = conv_res.scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Không tìm thấy cuộc trò chuyện."},
        )

    msg_res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at)
    )
    history = list(msg_res.scalars().all())

    if body.regenerate:
        if history and history[-1].role == "assistant":
            last_assistant = history.pop()
            await db.delete(last_assistant)
            await db.commit()
    else:
        validated_new, _ = validate_and_prepare_messages(
            [{"role": "user", "content": body.content}]
        )
        user_msg = Message(
            conversation_id=conv.id,
            user_id=user.id,
            role="user",
            content=validated_new[0]["content"],
            model_id=model_id,
            status="completed",
        )
        db.add(user_msg)
        if conv.title in {"Phiên trò chuyện mới", "New Chat"} or len(history) == 0:
            conv.title = _extract_title_preview(validated_new[0]["content"])
        conv.updated_at = utcnow()
        await db.commit()
        await db.refresh(user_msg)
        history.append(user_msg)

    raw_context: List[Dict[str, Any]] = [
        {"role": m.role, "content": m.content}
        for m in history[-20:]
        if m.role in {"system", "user", "assistant"} and m.status == "completed"
    ]
    prepared_messages, image_count = validate_and_prepare_messages(raw_context)

    job, queue = await create_and_dispatch_job(
        db=db,
        user=user,
        model_id=model_id,
        messages=prepared_messages,
        image_count=image_count,
        temperature=body.temperature,
        top_p=body.top_p,
        max_tokens=body.max_tokens,
        stream=True,
    )

    assistant_msg = Message(
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content="",
        model_id=model_id,
        status="streaming",
    )
    db.add(assistant_msg)
    await db.commit()
    await db.refresh(assistant_msg)
    assistant_msg_id = assistant_msg.id

    async def event_stream() -> AsyncGenerator[str, None]:
        settings = get_settings()
        t0 = time.monotonic()
        chunks: List[str] = []
        yield f"event: meta\ndata: {json.dumps({'job_id': job.id, 'message_id': assistant_msg_id, 'model': model_id})}\n\n"
        try:
            while True:
                remaining = settings.JOB_TIMEOUT_SECONDS - (time.monotonic() - t0)
                if remaining <= 0:
                    await worker_manager.cancel_job(job.id)
                    raise asyncio.TimeoutError()
                event = await asyncio.wait_for(queue.get(), timeout=remaining)
                etype = event.get("type")
                if etype == "chunk":
                    delta = str(event.get("delta") or "")
                    chunks.append(delta)
                    yield f"event: delta\ndata: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
                elif etype == "complete":
                    text = str(event.get("text") or "".join(chunks))
                    in_tok = int(event.get("input_tokens") or 0)
                    out_tok = int(event.get("output_tokens") or 0)
                    latency_ms = int(
                        event.get("latency_ms") or ((time.monotonic() - t0) * 1000)
                    )
                    note = event.get("token_estimation_note")
                    factory = get_session_factory()
                    async with factory() as sdb:
                        mres = await sdb.execute(
                            select(Message).where(Message.id == assistant_msg_id)
                        )
                        m = mres.scalar_one_or_none()
                        if m:
                            m.content = text
                            m.input_tokens = in_tok
                            m.output_tokens = out_tok
                            m.latency_ms = latency_ms
                            m.status = "completed"
                            await sdb.commit()
                    await finalize_job_and_usage(
                        job.id,
                        job.user_id,
                        None,
                        model_id,
                        "/api/chat/send",
                        "COMPLETED",
                        200,
                        text,
                        in_tok,
                        out_tok,
                        image_count,
                        latency_ms,
                        token_estimation_note=note,
                    )
                    yield f"event: done\ndata: {json.dumps({'message_id': assistant_msg_id, 'input_tokens': in_tok, 'output_tokens': out_tok, 'latency_ms': latency_ms})}\n\n"
                    return
                elif etype in {"error", "cancelled"}:
                    code = str(event.get("code") or "inference_error")
                    msg = str(event.get("message") or "Lỗi suy luận.")
                    partial = "".join(chunks)
                    factory = get_session_factory()
                    async with factory() as sdb:
                        mres = await sdb.execute(
                            select(Message).where(Message.id == assistant_msg_id)
                        )
                        m = mres.scalar_one_or_none()
                        if m:
                            m.content = partial
                            m.status = "cancelled" if etype == "cancelled" else "error"
                            m.error_message = msg
                            await sdb.commit()
                    await finalize_job_and_usage(
                        job.id,
                        job.user_id,
                        None,
                        model_id,
                        "/api/chat/send",
                        "CANCELLED" if etype == "cancelled" else "FAILED",
                        503 if code == "worker_offline" else 500,
                        partial or None,
                        0,
                        0,
                        image_count,
                        int((time.monotonic() - t0) * 1000),
                        error_code=code,
                        error_message=msg,
                    )
                    yield f"event: error\ndata: {json.dumps({'code': code, 'message': msg}, ensure_ascii=False)}\n\n"
                    return
        except asyncio.TimeoutError:
            factory = get_session_factory()
            async with factory() as sdb:
                mres = await sdb.execute(
                    select(Message).where(Message.id == assistant_msg_id)
                )
                m = mres.scalar_one_or_none()
                if m:
                    m.content = "".join(chunks)
                    m.status = "error"
                    m.error_message = "Quá thời gian chờ suy luận."
                    await sdb.commit()
            await finalize_job_and_usage(
                job.id,
                job.user_id,
                None,
                model_id,
                "/api/chat/send",
                "TIMEOUT",
                504,
                "".join(chunks) or None,
                0,
                0,
                image_count,
                int((time.monotonic() - t0) * 1000),
                error_code="queue_timeout",
                error_message="Quá thời gian chờ suy luận.",
            )
            yield f"event: error\ndata: {json.dumps({'code': 'queue_timeout', 'message': 'Quá thời gian chờ suy luận.'}, ensure_ascii=False)}\n\n"
        finally:
            await worker_manager.cleanup_job_stream(job.id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/chat/stop/{job_id}")
async def stop_generation(
    job_id: str,
    _: None = Depends(verify_csrf),
    user: User = Depends(get_current_user_from_session),
):
    sent = await worker_manager.cancel_job(job_id)
    return {"status": "cancel_requested", "dispatched": sent, "user_id": user.id}
