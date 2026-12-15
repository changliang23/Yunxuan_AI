"""Hooks 拦截层（PreToolUse / PostToolUse）。

借鉴 harness 的 hooks 机制：在工具执行前后插入通用回调，
用于预算检查、审计、结果脱敏、用量记录等，而不用改每个工具。

用法：
    from app.observability.hooks import get_hooks, HookContext

    hooks = get_hooks()
    hooks.register_pre("budget", my_budget_check)
    hooks.register_post("desensitize", my_desensitize)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from app.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class HookContext:
    """钩子上下文。"""
    tool_name: str
    tool_input: dict[str, Any] = field(default_factory=dict)
    user_id: str = ""
    tenant_id: int | None = None
    trace_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


# 钩子签名：(ctx, ...) -> None | str
# 返回字符串（错误信息）表示拦截，阻止执行
PreHook = Callable[[HookContext], str | None]
PostHook = Callable[[HookContext, "Any"], None]  # result


class HookRegistry:
    """钩子注册表。"""

    def __init__(self) -> None:
        self._pre_hooks: dict[str, PreHook] = {}
        self._post_hooks: dict[str, PostHook] = {}

    def register_pre(self, name: str, hook: PreHook) -> None:
        self._pre_hooks[name] = hook
        logger.debug(f"[Hooks] 注册 pre hook: {name}")

    def register_post(self, name: str, hook: PostHook) -> None:
        self._post_hooks[name] = hook
        logger.debug(f"[Hooks] 注册 post hook: {name}")

    def unregister(self, name: str) -> None:
        self._pre_hooks.pop(name, None)
        self._post_hooks.pop(name, None)

    def run_pre(self, ctx: HookContext) -> str | None:
        """运行所有 pre 钩子。返回非空字符串表示被拦截。"""
        for name, hook in self._pre_hooks.items():
            try:
                result = hook(ctx)
                if result:  # 非空 = 拦截
                    logger.warning(f"[Hooks] pre hook '{name}' 拦截: {result}")
                    return result
            except Exception as e:
                logger.warning(f"[Hooks] pre hook '{name}' 异常: {e}")
        return None

    def run_post(self, ctx: HookContext, result: Any) -> None:
        """运行所有 post 钩子。"""
        for name, hook in self._post_hooks.items():
            try:
                hook(ctx, result)
            except Exception as e:
                logger.warning(f"[Hooks] post hook '{name}' 异常: {e}")


# ---- 默认钩子实现 ----

def budget_pre_hook(ctx: HookContext) -> str | None:
    """超预算自动挂起：检查租户配额，超限返回拦截信息。"""
    if ctx.tenant_id is None:
        return None
    try:
        from app.tenant.usage import QuotaExceededError, check_quota
        check_quota(ctx.tenant_id)
    except QuotaExceededError as e:
        return str(e)  # 非空 = 拦截，挂起后续执行
    except Exception:
        pass
    return None


def desensitize_post_hook(ctx: HookContext, result: Any) -> None:
    """结果脱敏：对工具输出中的敏感 pattern 做过滤（占位）。"""
    # 复用 output_guard 的能力；此处保持轻量，只打日志
    logger.debug(f"[Hooks] post hook desensitize: {ctx.tool_name}")


def register_default_hooks() -> None:
    """注册平台默认钩子。"""
    hooks = get_hooks()
    hooks.register_pre("budget", budget_pre_hook)
    hooks.register_post("desensitize", desensitize_post_hook)


# 全局单例
_instance: HookRegistry | None = None


def get_hooks() -> HookRegistry:
    global _instance
    if _instance is None:
        _instance = HookRegistry()
        register_default_hooks()
    return _instance
