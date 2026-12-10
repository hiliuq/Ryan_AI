import asyncio
import os
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text

from app.api import admin, auth, chat, keys, usage, workers
from app.config import get_settings
from app.database import get_session_factory, init_db
from app.models import AccessKey, User
from app.services.worker_manager import worker_manager


async def _bootstrap_admin() -> None:
    settings = get_settings()
    if not settings.ADMIN_USERNAME:
        return
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(
            select(User).where(User.username == settings.ADMIN_USERNAME)
        )
        admin_user = res.scalar_one_or_none()
        if admin_user is None and (
            settings.ADMIN_PASSWORD_HASH
            or settings.ADMIN_PASSWORD
            or settings.BOOTSTRAP_ADMIN_ACCESS_KEY_HASH
        ):
            admin_user = User(
                username=settings.ADMIN_USERNAME,
                display_name="Administrator",
                role="admin",
                daily_request_limit=5000,
                daily_token_limit=5000000,
            )
            db.add(admin_user)
            await db.flush()
        if admin_user and settings.BOOTSTRAP_ADMIN_ACCESS_KEY_HASH:
            ak_res = await db.execute(
                select(AccessKey).where(
                    AccessKey.key_hash == settings.BOOTSTRAP_ADMIN_ACCESS_KEY_HASH
                )
            )
            if ak_res.scalar_one_or_none() is None:
                db.add(
                    AccessKey(
                        user_id=admin_user.id,
                        label="Bootstrap Admin Key",
                        key_prefix="ryan-ak-boot",
                        key_last4="boot",
                        key_hash=settings.BOOTSTRAP_ADMIN_ACCESS_KEY_HASH,
                    )
                )
        await db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await init_db()
        await _bootstrap_admin()
        print("[BOOT] Database initialization complete", flush=True)
    except Exception as exc:
        # Keep the HTTP process alive so Render can expose the real DB error
        # through logs and /healthz instead of reporting only a restart.
        print(
            f"[BOOT] Database initialization failed: {type(exc).__name__}: {exc}",
            flush=True,
        )
        traceback.print_exc()
    reaper_task = asyncio.create_task(worker_manager.reap_stale_workers_loop())
    try:
        yield
    finally:
        reaper_task.cancel()
        try:
            await reaper_task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Ryan_AI Platform",
        version="1.0.0",
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def security_and_size_middleware(request: Request, call_next: Any):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > settings.MAX_REQUEST_BYTES:
                    return JSONResponse(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        content={
                            "error": {
                                "code": "request_too_large",
                                "message": "Kích thước request vượt quá giới hạn cho phép.",
                            }
                        },
                    )
            except ValueError:
                pass

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            code = detail.get("code", "http_error")
            message = detail.get("message", str(detail))
        else:
            code = "http_error"
            message = str(detail)

        if request.url.path.startswith("/v1/"):
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "error": {
                        "message": message,
                        "type": "api_error",
                        "code": code,
                    }
                },
                headers=exc.headers or {},
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": {"code": code, "message": message}},
            headers=exc.headers or {},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _exc: Exception):
        if request.url.path.startswith("/v1/"):
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "message": "Lỗi hệ thống nội bộ.",
                        "type": "server_error",
                        "code": "server_error",
                    }
                },
            )
        return JSONResponse(
            status_code=500,
            content={"detail": {"code": "server_error", "message": "Lỗi hệ thống nội bộ."}},
        )

    app.include_router(auth.router)
    app.include_router(keys.router)
    app.include_router(usage.router)
    app.include_router(workers.router)
    app.include_router(chat.router)
    app.include_router(admin.router)

    @app.get("/healthz")
    async def healthz():
        db_ok = False
        try:
            factory = get_session_factory()
            async with factory() as db:
                await db.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        _, cluster_state = await worker_manager.get_availability()
        return JSONResponse(
            status_code=200 if db_ok else 503,
            content={
                "status": "ok" if db_ok else "degraded",
                "database": "connected" if db_ok else "error",
                "worker_cluster": cluster_state,
                "active_workers": len(worker_manager.snapshot()),
            },
        )

    @app.get("/healthz/live")
    async def liveness():
        return {"status": "alive"}

    dist_path = Path(settings.FRONTEND_DIST_DIR)
    if dist_path.exists() and (dist_path / "index.html").exists():
        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith(("api/", "v1/", "internal/", "healthz")):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (dist_path / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and str(candidate).startswith(str(dist_path.resolve()))
            ):
                return FileResponse(candidate)
            return FileResponse(dist_path / "index.html")

    return app


app = create_app()
