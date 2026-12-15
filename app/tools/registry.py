"""ToolRegistry - 工具注册与统一执行。

6 层执行管道：
  1. Input Validation (Pydantic)
  2. Authorization (RBAC/ABAC)
  3. Policy Check (PolicyEngine)
  4. Audit Log (审计日志)
  5. Execution (BaseTool.execute)
  6. Output Validation (Pydantic)
"""

from __future__ import annotations

import time
from typing import Any

from app.exceptions import (
    ToolApprovalRequiredError,
    ToolNotFoundError,
    ToolPermissionDeniedError,
)
from app.logging_config import get_logger

from .base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = get_logger(__name__)


class ToolRegistry:
    """工具注册表。

    负责工具注册、查找、统一执行。
    执行时经过 6 层管道。
    """

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}
        # per-tool 动态 HITL 覆盖：tool_name -> 是否需要人工审批
        # 不设置时回退到权限等级默认（WRITE/HIGH_RISK 需审批）
        self._hitl_overrides: dict[str, bool] = {}
        # 接线的管道组件（启动时注入）：策略引擎 + 审计日志
        self._default_policy_engine: Any = None
        self._default_audit_logger: Any = None

    def configure_pipeline(
        self,
        policy_engine: Any = None,
        audit_logger: Any = None,
    ) -> None:
        """在启动时注入策略引擎与审计日志，使 L3/L4 真正生效。"""
        if policy_engine is not None:
            self._default_policy_engine = policy_engine
        if audit_logger is not None:
            self._default_audit_logger = audit_logger

    def set_tool_hitl(self, tool_name: str, required: bool) -> None:
        """动态开启/关闭某个工具的人工审批（per-tool HITL）。"""
        self._hitl_overrides[tool_name] = required

    # ---- 注册 ----

    def register(self, tool: BaseTool) -> None:
        """注册一个工具。"""
        if tool.name in self._tools:
            logger.warning(f"工具 {tool.name} 已存在，将被覆盖")
        self._tools[tool.name] = tool
        logger.debug(f"已注册工具: {tool.name} ({tool.permission.value})")

    def register_all(self, tools: list[BaseTool]) -> None:
        """批量注册工具。"""
        for tool in tools:
            self.register(tool)

    # ---- 查询 ----

    def get(self, name: str) -> BaseTool:
        """获取工具，不存在则抛出异常。"""
        tool = self._tools.get(name)
        if tool is None:
            raise ToolNotFoundError(f"工具不存在: {name}")
        return tool

    def list(self) -> list[dict[str, Any]]:
        """列出所有工具的元信息。"""
        result = []
        for t in self._tools.values():
            result.append({
                "name": t.name,
                "description": t.description,
                "permission": t.permission.value,
                "category": getattr(t, "category", "general"),
                "input_schema": getattr(t, "input_schema", None) or {},
                "output_schema": getattr(t, "output_schema", None) or {},
            })
        return result

    def list_tools(self) -> list[BaseTool]:
        """获取所有工具实例列表。"""
        return list(self._tools.values())

    def get_by_permission(self, level: ToolPermission) -> list[BaseTool]:
        """按权限等级筛选工具。"""
        return [t for t in self._tools.values() if t.permission == level]

    def get_langchain_tools(self) -> list:
        """获取所有 LangChain 格式工具（供 Agent 使用）。"""
        return [t.to_langchain_tool() for t in self._tools.values()]

    # ---- 执行 ----

    def execute(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        context: ToolContext | None = None,
        *,
        policy_engine: Any = None,
        approval_callback: Any = None,
        audit_logger: Any = None,
    ) -> ToolResult:
        """统一执行工具（6 层管道）。

        Args:
            tool_name: 工具名称
            tool_input: 工具输入（dict 或 Pydantic 模型）
            context: 执行上下文
            policy_engine: 策略引擎（可选，用于 WRITE/HIGH_RISK 检查）
            approval_callback: 审批回调（可选，需要审批时调用）
            audit_logger: 审计日志（可选）

        Returns:
            ToolResult
        """
        ctx = context or ToolContext()
        start = time.time()

        # Layer 0: 查找工具
        tool = self.get(tool_name)

        # Layer 1: 输入验证（由 tool.run 内部完成）
        logger.debug(f"执行工具: {tool_name}, permission={tool.permission.value}")

        # 未显式传入时，使用启动时接线的默认组件
        if policy_engine is None:
            policy_engine = self._default_policy_engine
        if audit_logger is None:
            audit_logger = self._default_audit_logger

        # Layer 2: 授权检查（RBAC：admin 角色只读，不允许写操作）
        self._check_authorization(tool, ctx)

        # Layer 3: 策略检查（WRITE / HIGH_RISK 需要审批；per-tool 覆盖优先）
        approval_result = self._check_policy(
            tool, tool_input, ctx, policy_engine, approval_callback,
            hitl_override=self._hitl_overrides.get(tool_name),
        )
        if approval_result == "pending":
            # 审批中，返回待审批结果
            return ToolResult(
                success=False,
                error=f"工具 {tool_name} 需要审批",
                audit_info={"approval_status": "pending"},
            )
        if approval_result == "rejected":
            raise ToolPermissionDeniedError(
                f"工具 {tool_name} 被拒绝执行",
                details={"tool": tool_name, "reason": "approval rejected"},
            )

        # Layer 4: 审计（执行前）
        if audit_logger is not None:
            try:
                audit_logger.log_tool_call(
                    tool_name=tool_name,
                    tool_input=tool_input,
                    user_id=ctx.user_id,
                    session_id=ctx.session_id,
                    trace_id=ctx.trace_id,
                )
            except Exception as e:
                logger.warning(f"审计日志记录失败: {e}")

        # Layer 4.5: PreToolUse hooks（预算检查 / 拦截）
        from app.observability.hooks import HookContext, get_hooks
        hook_ctx = HookContext(
            tool_name=tool_name,
            tool_input=tool_input,
            user_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            trace_id=ctx.trace_id,
        )
        blocked = get_hooks().run_pre(hook_ctx)
        if blocked:
            return ToolResult(success=False, error=f"工具被钩子拦截: {blocked}")

        # Layer 5 & 6: 执行 + 输出验证（由 tool.run 内部完成）
        # 包一层 trace span，让可观测性 trace_records 表有真实数据
        try:
            from app.observability.tracer import get_tracer
            tracer = get_tracer()
            span = tracer.start_span(f"tool:{tool_name}", span_type="tool_call")
            span.user_id = ctx.user_id
            span.session_id = ctx.session_id
            span.workflow_id = ctx.tenant_id and str(ctx.tenant_id) or ""
        except Exception:
            span = None

        try:
            result = tool.run(tool_input, ctx)
        except Exception as e:
            if span is not None:
                try:
                    tracer.end_span(span, status="failed", metadata={"error": str(e)})
                except Exception:
                    pass
            raise

        if span is not None:
            try:
                tracer.end_span(span, status="success" if result.success else "failed")
            except Exception:
                pass

        # Layer 6.5: PostToolUse hooks（脱敏 / 用量）
        get_hooks().run_post(hook_ctx, result)

        # Layer 4: 审计（执行后）
        if audit_logger is not None:
            try:
                audit_logger.log_tool_result(
                    tool_name=tool_name,
                    success=result.success,
                    error=result.error,
                    execution_time_ms=result.execution_time_ms,
                    trace_id=ctx.trace_id,
                )
            except Exception as e:
                logger.warning(f"审计日志记录失败: {e}")

        total_ms = round((time.time() - start) * 1000, 2)
        logger.debug(
            f"工具 {tool_name} 执行完成: "
            f"success={result.success}, time={total_ms}ms"
        )
        return result

    async def aexecute(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        context: ToolContext | None = None,
        *,
        policy_engine: Any = None,
        approval_callback: Any = None,
        audit_logger: Any = None,
    ) -> ToolResult:
        """异步版本的 execute。"""
        ctx = context or ToolContext()
        start = time.time()

        tool = self.get(tool_name)
        logger.debug(f"[async] 执行工具: {tool_name}, permission={tool.permission.value}")

        if policy_engine is None:
            policy_engine = self._default_policy_engine
        if audit_logger is None:
            audit_logger = self._default_audit_logger

        self._check_authorization(tool, ctx)

        approval_result = self._check_policy(
            tool, tool_input, ctx, policy_engine, approval_callback,
            hitl_override=self._hitl_overrides.get(tool_name),
        )
        if approval_result == "pending":
            return ToolResult(
                success=False,
                error=f"工具 {tool_name} 需要审批",
                audit_info={"approval_status": "pending"},
            )
        if approval_result == "rejected":
            raise ToolPermissionDeniedError(
                f"工具 {tool_name} 被拒绝执行",
                details={"tool": tool_name},
            )

        if audit_logger is not None:
            try:
                audit_logger.log_tool_call(
                    tool_name=tool_name,
                    tool_input=tool_input,
                    user_id=ctx.user_id,
                    session_id=ctx.session_id,
                    trace_id=ctx.trace_id,
                )
            except Exception as e:
                logger.warning(f"审计日志记录失败: {e}")

        # Layer 4.5: PreToolUse hooks（与 sync 路径一致）
        from app.observability.hooks import HookContext, get_hooks
        hook_ctx = HookContext(
            tool_name=tool_name,
            tool_input=tool_input,
            user_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            trace_id=ctx.trace_id,
        )
        blocked = get_hooks().run_pre(hook_ctx)
        if blocked:
            return ToolResult(success=False, error=f"工具被钩子拦截: {blocked}")

        result = await tool.arun(tool_input, ctx)

        get_hooks().run_post(hook_ctx, result)

        if audit_logger is not None:
            try:
                audit_logger.log_tool_result(
                    tool_name=tool_name,
                    success=result.success,
                    error=result.error,
                    execution_time_ms=result.execution_time_ms,
                    trace_id=ctx.trace_id,
                )
            except Exception as e:
                logger.warning(f"审计日志记录失败: {e}")

        total_ms = round((time.time() - start) * 1000, 2)
        logger.debug(
            f"[async] 工具 {tool_name} 执行完成: "
            f"success={result.success}, time={total_ms}ms"
        )
        return result

    # ---- 内部检查 ----

    @staticmethod
    def _check_authorization(tool: BaseTool, context: ToolContext) -> None:
        """授权检查（RBAC）。

        规则：
        - READ 级工具：所有已认证用户可用。
        - WRITE / HIGH_RISK / SYSTEM 级工具：admin 角色仅限管理用途，
          不允许发起写操作（与工作流端点的角色策略一致）；
          developer / demo 等业务角色进入后续策略检查。
        """
        if tool.permission == ToolPermission.READ:
            return
        roles = set(context.user_roles or [])
        if "admin" in roles:
            raise ToolPermissionDeniedError(
                f"admin 角色为管理账户，不允许执行写工具 {tool.name}",
                details={"tool": tool.name, "permission": tool.permission.value},
            )

    @staticmethod
    def _check_policy(
        tool: BaseTool,
        tool_input: dict[str, Any],
        context: ToolContext,
        policy_engine: Any,
        approval_callback: Any,
        hitl_override: bool | None = None,
    ) -> str:
        """策略检查，返回 approved / pending / rejected。

        hitl_override 非 None 时优先于权限等级默认（per-tool 动态 HITL）：
        True  → 强制走审批；False → 免审批直接放行。
        """
        # per-tool 动态覆盖优先
        if hitl_override is True:
            if approval_callback is None:
                return "pending"
            try:
                approved = approval_callback(
                    tool_name=tool.name,
                    tool_input=tool_input,
                    permission=tool.permission.value,
                    user_id=context.user_id,
                )
                return "approved" if approved else "rejected"
            except Exception as e:
                logger.warning(f"审批回调失败: {e}")
                return "rejected"
        if hitl_override is False:
            return "approved"

        # READ 级自动批准
        if tool.permission == ToolPermission.READ:
            return "approved"

        # 无策略引擎时的默认行为
        if policy_engine is None:
            # WRITE 和 HIGH_RISK 默认需要审批
            if tool.permission in (ToolPermission.WRITE, ToolPermission.HIGH_RISK):
                if approval_callback is None:
                    # 无审批回调，直接拒绝（安全默认）
                    return "rejected"
                # 调用审批回调
                try:
                    approved = approval_callback(
                        tool_name=tool.name,
                        tool_input=tool_input,
                        permission=tool.permission.value,
                        user_id=context.user_id,
                    )
                    return "approved" if approved else "rejected"
                except Exception as e:
                    logger.warning(f"审批回调失败: {e}")
                    return "rejected"
            return "approved"

        # 有策略引擎时，委托给策略引擎
        try:
            decision = policy_engine.evaluate(
                tool=tool,
                tool_input=tool_input,
                context=context,
            )
            if decision == "approve":
                return "approved"
            if decision == "deny":
                return "rejected"
            if decision == "pending":
                if approval_callback:
                    approved = approval_callback(
                        tool_name=tool.name,
                        tool_input=tool_input,
                        permission=tool.permission.value,
                        user_id=context.user_id,
                    )
                    return "approved" if approved else "rejected"
                return "pending"
            return "rejected"
        except Exception as e:
            logger.warning(f"策略引擎评估失败: {e}")
            return "rejected"

    # ---- 便捷方法 ----

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)


# 全局单例
_instance: ToolRegistry | None = None


def get_tool_registry() -> ToolRegistry:
    """获取全局 ToolRegistry 单例。"""
    global _instance
    if _instance is None:
        _instance = ToolRegistry()
    return _instance
