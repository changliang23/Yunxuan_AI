"""BaseTool 抽象基类 —— 所有工具的父类。

设计原则：
- 工具必须 Domain Specific，禁止通用 HTTP / 通用 Shell
- 输入输出必须有 Pydantic 模型强约束
- 权限等级：READ / WRITE / HIGH_RISK / SYSTEM
- 执行结果统一为 ToolResult，包含 success/data/error
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Optional, Type

from pydantic import BaseModel

from app.exceptions import (
    ToolError,
    ToolInputValidationError,
    ToolOutputValidationError,
)
from app.models.base import PlatformBaseModel


class ToolPermission(str, Enum):
    """工具权限等级。"""
    READ = "read"                    # 只读操作，自动执行
    WRITE = "write"                  # 写入操作，需审批
    HIGH_RISK = "high_risk"          # 高风险操作，需高级审批
    SYSTEM = "system"                # 系统级操作，仅内部使用


class ToolContext(PlatformBaseModel):
    """工具执行上下文。"""
    user_id: str = ""
    user_roles: list[str] = []
    session_id: str = ""
    trace_id: str = ""
    workspace_dir: str = ""
    tenant_id: int | None = None  # 多租户：配额/钩子按租户隔离
    extra: dict[str, Any] = {}


class ToolResult(PlatformBaseModel):
    """工具执行结果。"""
    success: bool
    data: Any = None
    error: str = ""
    execution_time_ms: float = 0.0
    audit_info: dict[str, Any] = {}


class BaseTool(ABC):
    """工具抽象基类。

    所有工具必须继承此类，并实现：
    - name: 工具唯一名称（kebab-case 或 snake_case）
    - description: 工具描述（给 LLM 看）
    - permission: 权限等级
    - input_model: 输入 Pydantic 模型
    - output_model: 输出 Pydantic 模型
    - execute(): 实际执行逻辑
    """

    name: str = ""
    description: str = ""
    permission: ToolPermission = ToolPermission.READ

    # 子类需通过属性返回 Pydantic model 类
    @property
    def input_model(self) -> Type[BaseModel]:
        """输入 Pydantic 模型类。"""
        raise NotImplementedError

    @property
    def output_model(self) -> Type[BaseModel]:
        """输出 Pydantic 模型类。"""
        raise NotImplementedError

    def __init__(self) -> None:
        if not self.name:
            raise ValueError(f"{self.__class__.__name__} 必须定义 name")
        if not self.description:
            raise ValueError(f"{self.__class__.__name__} 必须定义 description")

    # ---- 公开入口 ----

    def run(
        self,
        tool_input: dict[str, Any] | BaseModel,
        context: ToolContext | None = None,
    ) -> ToolResult:
        """执行工具（同步）。

        执行管道：输入验证 → 执行 → 输出验证
        """
        import time
        start = time.time()
        ctx = context or ToolContext()

        try:
            # 1. 输入验证
            validated_input = self._validate_input(tool_input)

            # 2. 执行
            result = self.execute(validated_input, ctx)

            # 3. 输出验证
            self._validate_output(result)

            result.execution_time_ms = round((time.time() - start) * 1000, 2)
            return result

        except ToolError:
            raise
        except Exception as e:
            return ToolResult(
                success=False,
                error=f"{type(e).__name__}: {e}",
                execution_time_ms=round((time.time() - start) * 1000, 2),
            )

    async def arun(
        self,
        tool_input: dict[str, Any] | BaseModel,
        context: ToolContext | None = None,
    ) -> ToolResult:
        """执行工具（异步）。

        默认委托给同步 run()，子类可覆盖实现真正的异步。
        """
        return self.run(tool_input, context)

    # ---- 子类实现 ----

    @abstractmethod
    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        """实际执行逻辑，由子类实现。

        Args:
            validated_input: 已经过 Pydantic 验证的输入
            context: 执行上下文

        Returns:
            ToolResult 实例
        """
        ...

    # ---- 验证 ----

    def _validate_input(self, tool_input: dict[str, Any] | BaseModel) -> BaseModel:
        """输入验证。"""
        try:
            if isinstance(tool_input, BaseModel):
                return self.input_model.model_validate(tool_input.model_dump())
            return self.input_model.model_validate(tool_input)
        except Exception as e:
            raise ToolInputValidationError(
                f"工具 {self.name} 输入验证失败: {e}",
                details={"tool": self.name, "error": str(e)},
            ) from e

    def _validate_output(self, result: ToolResult) -> None:
        """输出验证（仅验证成功的 data 字段）。"""
        if not result.success:
            return
        try:
            # data 必须能被 output_model 验证
            self.output_model.model_validate(result.data)
        except Exception as e:
            raise ToolOutputValidationError(
                f"工具 {self.name} 输出验证失败: {e}",
                details={"tool": self.name, "error": str(e)},
            ) from e

    # ---- LangChain 兼容 ----

    def to_langchain_tool(self):
        """转换为 LangChain Tool（供 Agent 使用）。"""
        from langchain_core.tools import StructuredTool

        def _func(**kwargs):
            result = self.run(kwargs)
            if result.success:
                return result.data.model_dump() if hasattr(result.data, "model_dump") else result.data
            raise RuntimeError(result.error)

        async def _afunc(**kwargs):
            result = await self.arun(kwargs)
            if result.success:
                return result.data.model_dump() if hasattr(result.data, "model_dump") else result.data
            raise RuntimeError(result.error)

        return StructuredTool.from_function(
            func=_func,
            coroutine=_afunc,
            name=self.name,
            description=self.description,
            args_schema=self.input_model,
        )
