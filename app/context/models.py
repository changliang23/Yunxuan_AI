"""Context Platform 数据模型。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from app.models.base import PlatformBaseModel


class DocumentSource(str, Enum):
    """文档来源。"""
    JIRA = "jira"
    CONFLUENCE = "confluence"
    CODE = "code"
    WIKI = "wiki"
    MANUAL = "manual"
    WORKFLOW = "workflow"
    UNKNOWN = "unknown"


class ChunkACL(PlatformBaseModel):
    """Chunk 访问控制。"""
    read_users: list[str] = []
    read_groups: list[str] = []
    read_roles: list[str] = []


class ChunkMetadata(PlatformBaseModel):
    """Chunk 元数据（13 字段标准）。"""
    source: DocumentSource = DocumentSource.UNKNOWN
    source_id: str = ""          # 原始系统 ID（如 issue key / page id）
    document_id: str = ""       # 文档 ID
    chunk_index: int = 0
    total_chunks: int = 0
    title: str = ""
    url: str = ""
    author: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    tags: list[str] = []
    project: str = ""
    space: str = ""
    extra: dict[str, Any] = {}


class Chunk(PlatformBaseModel):
    """单个文本块。"""
    chunk_id: str = ""
    content: str
    metadata: ChunkMetadata = ChunkMetadata()
    acl: ChunkACL = ChunkACL()
    score: float = 0.0


class RetrievalResult(PlatformBaseModel):
    """检索结果。"""
    query: str
    chunks: list[Chunk] = []
    total_count: int = 0
    search_time_ms: float = 0.0
