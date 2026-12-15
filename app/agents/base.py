"""Specialist Agent 基类。

所有 Specialist Agent 继承此类，提供统一的：
- LLM 调用封装
- 上下文组装
- 工具调用
- 状态更新
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.llm.client import LLMClient, get_llm_client
from app.logging_config import get_logger
from app.tools.base import ToolContext
from app.tools.registry import ToolRegistry, get_tool_registry

logger = get_logger(__name__)


class BaseSpecialistAgent(ABC):
    """Specialist Agent 基类。"""

    name: str = ""
    role: str = ""
    system_prompt: str = ""

    def __init__(
        self,
        llm: LLMClient | None = None,
        tools: ToolRegistry | None = None,
    ) -> None:
        self._llm = llm or get_llm_client()
        self._tools = tools or get_tool_registry()
        self._tool_context = ToolContext()

    @abstractmethod
    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """执行 Specialist 的任务，返回更新后的状态。

        Args:
            state: 当前 Agent 状态（dict 形式，LangGraph 兼容）

        Returns:
            更新后的状态字段（dict，会被合并到全局 state）
        """
        ...

    def _call_llm(self, prompt: str, system: str = "") -> str:
        """调用 LLM。"""
        system_final = system or self.system_prompt
        return self._llm.call(prompt, system=system_final)

    async def _acall_llm(self, prompt: str, system: str = "") -> str:
        """异步调用 LLM。"""
        system_final = system or self.system_prompt
        return await self._llm.acall(prompt, system=system_final)

    def _execute_tool(self, tool_name: str, tool_input: dict[str, Any]) -> Any:
        """执行工具。"""
        return self._tools.execute(tool_name, tool_input, self._tool_context)

    async def _aexecute_tool(self, tool_name: str, tool_input: dict[str, Any]) -> Any:
        """异步执行工具。"""
        return await self._tools.aexecute(tool_name, tool_input, self._tool_context)
