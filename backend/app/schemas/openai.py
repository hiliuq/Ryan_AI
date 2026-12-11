from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field


class ImageUrlPart(BaseModel):
    url: str
    detail: Optional[Literal["auto", "low", "high"]] = "auto"


class TextContentPart(BaseModel):
    type: Literal["text"]
    text: str


class ImageContentPart(BaseModel):
    type: Literal["image_url"]
    image_url: ImageUrlPart


ContentPart = Union[TextContentPart, ImageContentPart]


class OpenAIMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: Union[str, List[ContentPart]]
    name: Optional[str] = None


class ChatCompletionRequest(BaseModel):
    model: str = "qwen2.5-vl-7b-abliterated"
    messages: List[OpenAIMessage] = Field(min_length=1, max_length=100)
    temperature: Optional[float] = Field(default=0.7, ge=0.0, le=2.0)
    top_p: Optional[float] = Field(default=0.8, gt=0.0, le=1.0)
    max_tokens: Optional[int] = Field(default=2048, ge=1, le=8192)
    stream: bool = False
    stop: Optional[Union[str, List[str]]] = None
    user: Optional[str] = None


class ModelCard(BaseModel):
    id: str
    object: str = "model"
    created: int = 1735689600
    owned_by: str = "Ryan_AI"
    capabilities: Dict[str, Any] = Field(
        default_factory=lambda: {"vision": True, "streaming": True}
    )


class ModelListResponse(BaseModel):
    object: str = "list"
    data: List[ModelCard]
