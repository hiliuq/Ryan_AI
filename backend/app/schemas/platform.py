from datetime import datetime
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field


class AccessKeyLoginRequest(BaseModel):
    access_key: str = Field(min_length=8, max_length=256)


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class LanguageUpdateRequest(BaseModel):
    preferred_language: str = Field(pattern="^(vi|en)$")


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    rate_limit_rpm: int = Field(default=30, ge=1, le=300)
    daily_request_limit: int = Field(default=500, ge=1, le=50000)


class ApiKeyUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    rate_limit_rpm: Optional[int] = Field(default=None, ge=1, le=300)
    daily_request_limit: Optional[int] = Field(default=None, ge=1, le=50000)


class ConversationCreateRequest(BaseModel):
    title: Optional[str] = Field(default="Phiên trò chuyện mới", max_length=200)
    model_id: str = Field(default="qwen2.5-vl-7b-abliterated", max_length=64)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class WebChatSendRequest(BaseModel):
    conversation_id: str
    content: Union[str, List[dict[str, Any]]]
    model: str = "qwen2.5-vl-7b-abliterated"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.8, gt=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=1, le=8192)
    regenerate: bool = False


class AdminCreateUserRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern="^[a-zA-Z0-9_.-]+$")
    display_name: Optional[str] = Field(default=None, max_length=120)
    role: str = Field(default="user", pattern="^(user|admin)$")
    daily_request_limit: int = Field(default=500, ge=1, le=100000)
    daily_token_limit: int = Field(default=500000, ge=1000, le=50000000)


class AdminUpdateUserRequest(BaseModel):
    is_suspended: Optional[bool] = None
    suspension_reason: Optional[str] = Field(default=None, max_length=255)
    daily_request_limit: Optional[int] = Field(default=None, ge=1, le=100000)
    daily_token_limit: Optional[int] = Field(default=None, ge=1000, le=50000000)
    is_active: Optional[bool] = None


class AdminCreateAccessKeyRequest(BaseModel):
    user_id: str
    label: str = Field(default="Access Key", min_length=1, max_length=120)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)


class AdminCreateApiKeyRequest(BaseModel):
    user_id: str
    name: str = Field(min_length=1, max_length=120)
    rate_limit_rpm: int = Field(default=30, ge=1, le=300)
    daily_request_limit: int = Field(default=500, ge=1, le=50000)


class AdminSettingsUpdateRequest(BaseModel):
    maintenance_mode: Optional[bool] = None
    default_daily_request_limit: Optional[int] = Field(default=None, ge=1, le=100000)
    announcement: Optional[str] = Field(default=None, max_length=500)


class WorkerStatusPublic(BaseModel):
    worker_id: str
    status: str
    model_id: str
    gpu_count: int
    active_jobs: int
    max_concurrent_jobs: int
    last_heartbeat_at: Optional[datetime] = None
