"""记忆工具 —— 让 Agent 在工作流中自行管理记忆。

对应 Hermes 的 memory 工具：add / remove（read 由 system_prompt 注入代替）。
"""

from __future__ import annotations

from typing import Any, Type

from pydantic import BaseModel, Field

from app.logging_config import get_logger
from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

from .service import get_memory_service

logger = get_logger(__name__)


class MemoryAddInput(BaseModel):
    content: str = Field(description="要记住的内容：偏好 / 项目事实 / 教训")
    kind: str = Field(default="preference", description="preference | fact | lesson")
    importance: int = Field(default=1, description="重要性 1~5")


class MemoryAddOutput(BaseModel):
    memory_id: int
    message: str


class MemoryAddTool(BaseTool):
    name = "memory_add"
    description = "记住关于用户偏好、项目事实或教训。写入后会在未来会话中自动注入。"
    permission = ToolPermission.WRITE

    @property
    def input_model(self) -> Type[BaseModel]:
        return MemoryAddInput

    @property
    def output_model(self) -> Type[BaseModel]:
        return MemoryAddOutput

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        inp = MemoryAddInput.model_validate(validated_input.model_dump())
        svc = get_memory_service()
        mem = svc.add(
            user_id=context.user_id or "anonymous",
            content=inp.content,
            kind=inp.kind,
            importance=inp.importance,
        )
        return ToolResult(
            success=True,
            data=MemoryAddOutput(memory_id=mem.id, message="已记住"),
        )


class MemorySearchInput(BaseModel):
    keyword: str = Field(default="", description="关键词，留空返回最近记忆")


class MemorySearchOutput(BaseModel):
    memories: list[dict[str, Any]]


class MemorySearchTool(BaseTool):
    name = "memory_search"
    description = "搜索该用户的历史记忆（偏好 / 事实 / 教训）。"
    permission = ToolPermission.READ

    @property
    def input_model(self) -> Type[BaseModel]:
        return MemorySearchInput

    @property
    def output_model(self) -> Type[BaseModel]:
        return MemorySearchOutput

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        inp = MemorySearchInput.model_validate(validated_input.model_dump())
        svc = get_memory_service()
        rows = svc.search(context.user_id or "anonymous", keyword=inp.keyword)
        return ToolResult(
            success=True,
            data=MemorySearchOutput(memories=[
                {"id": r.id, "kind": r.kind, "content": r.content, "importance": r.importance}
                for r in rows
            ]),
        )


class MemoryRemoveInput(BaseModel):
    memory_id: int = Field(description="要删除的记忆 ID")


class MemoryRemoveOutput(BaseModel):
    removed: bool


class MemoryRemoveTool(BaseTool):
    name = "memory_remove"
    description = "删除一条不再相关的记忆。"
    permission = ToolPermission.WRITE

    @property
    def input_model(self) -> Type[BaseModel]:
        return MemoryRemoveInput

    @property
    def output_model(self) -> Type[BaseModel]:
        return MemoryRemoveOutput

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        inp = MemoryRemoveInput.model_validate(validated_input.model_dump())
        svc = get_memory_service()
        ok = svc.remove(inp.memory_id, user_id=context.user_id or "anonymous")
        return ToolResult(success=True, data=MemoryRemoveOutput(removed=ok))


def register_memory_tools() -> None:
    """把记忆工具注册到全局 ToolRegistry。"""
    from app.tools.registry import get_tool_registry
    registry = get_tool_registry()
    tools = [MemoryAddTool(), MemorySearchTool(), MemoryRemoveTool()]
    for t in tools:
        setattr(t, "category", "memory")
    registry.register_all(tools)
