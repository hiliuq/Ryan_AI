from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_database_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return "sqlite+aiosqlite:///./ryan_ai_dev.db"
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Ryan_AI"
    ENVIRONMENT: str = "production"
    DEBUG: bool = False

    DATABASE_URL: str = "sqlite+aiosqlite:///./ryan_ai_dev.db"
    SECRET_KEY: str = ""
    API_KEY_PEPPER: str = ""
    WORKER_TOKEN_HASH: str = ""

    PUBLIC_BASE_URL: str = ""
    ALLOWED_ORIGINS: str = ""

    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD_HASH: str = ""
    # Render Free can provide this as a secret without requiring a shell.
    # ADMIN_PASSWORD_HASH remains preferred when both are configured.
    ADMIN_PASSWORD: str = ""
    BOOTSTRAP_ADMIN_ACCESS_KEY_HASH: str = ""

    MODEL_DEFAULT_ID: str = "qwen2.5-vl-7b-abliterated"
    MODEL_HF_ID: str = "huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated"

    SESSION_TTL_SECONDS: int = 86400 * 7
    WORKER_HEARTBEAT_TIMEOUT_SECONDS: int = 45
    JOB_TIMEOUT_SECONDS: int = 180
    MAX_REQUEST_BYTES: int = 15 * 1024 * 1024
    MAX_IMAGE_BYTES: int = 8 * 1024 * 1024
    MAX_IMAGES_PER_REQUEST: int = 4

    FRONTEND_DIST_DIR: str = str(
        Path(__file__).resolve().parents[2] / "frontend" / "dist"
    )

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _clean_db_url(cls, value: str) -> str:
        return _normalize_database_url(str(value or ""))

    def model_post_init(self, __context: object) -> None:
        if self.is_production:
            missing = [
                name
                for name, value in (
                    ("SECRET_KEY", self.SECRET_KEY),
                    ("API_KEY_PEPPER", self.API_KEY_PEPPER),
                )
                if not value.strip()
            ]
            if missing:
                names = ", ".join(missing)
                raise RuntimeError(
                    f"Missing required production environment variables: {names}"
                )

    @property
    def cors_origins(self) -> List[str]:
        origins = [
            o.strip().rstrip("/")
            for o in self.ALLOWED_ORIGINS.split(",")
            if o.strip()
        ]
        if self.PUBLIC_BASE_URL:
            pub = self.PUBLIC_BASE_URL.strip().rstrip("/")
            if pub and pub not in origins:
                origins.append(pub)
        return origins

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production" and not self.DEBUG


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
