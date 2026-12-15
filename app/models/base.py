"""基础 Pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, ConfigDict


class PlatformBaseModel(BaseModel):
    """平台基础模型。"""
    model_config = ConfigDict(
        extra="forbid",
        frozen=False,
        use_enum_values=True,
    )


class IdentifiedModel(PlatformBaseModel):
    """带 ID 和时间戳的基础模型。"""

    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ResultBase(PlatformBaseModel):
    """操作结果基础模型。"""

    success: bool
    message: str = ""
    data: Any = None
    error: str | None = None
