"""PolicyEngine —— 工具策略引擎。

三级策略：
- READ: 自动放行
- WRITE: 需要审批
- HIGH_RISK: 需要高级审批
- SYSTEM: 仅内部使用

三种预设策略：
- default(): 默认策略（READ=自动, WRITE=审批, HIGH_RISK=审批）
- strict(): 严格策略（所有写入都需审批，HIGH_RISK=拒绝）
- permissive(): 宽松策略（所有操作自动放行，仅用于测试）
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from app.logging_config import get_logger
from app.tools.base import ToolPermission

logger = get_logger(__name__)


class PolicyDecision(str, Enum):
    """策略决策结果。"""
    APPROVE = "approve"
    DENY = "deny"
    PENDING = "pending"  # 需要人工审批


class PolicyRule:
    """策略规则。"""

    def __init__(
        self,
        tool_pattern: str,
        decision: PolicyDecision,
        permission: ToolPermission | None = None,
    ) -> None:
        self.tool_pattern = tool_pattern  # 支持 * 通配
        self.decision = decision
        self.permission = permission

    def matches(self, tool_name: str, permission: ToolPermission) -> bool:
        """判断规则是否匹配。"""
        import fnmatch
        if self.permission and self.permission != permission:
            return False
        return fnmatch.fnmatch(tool_name, self.tool_pattern)


class PolicyEngine:
    """策略引擎。

    评估工具调用是否被允许、拒绝或需要审批。
    """

    def __init__(self, rules: list[PolicyRule] | None = None) -> None:
        self._rules = rules or []

    # ---- 预设策略 ----

    @classmethod
    def default(cls) -> "PolicyEngine":
        """默认策略。

        - READ: 自动放行
        - WRITE: 需要审批
        - HIGH_RISK: 需要审批
        - SYSTEM: 拒绝
        """
        return cls(rules=[
            PolicyRule("*", PolicyDecision.APPROVE, ToolPermission.READ),
            PolicyRule("*", PolicyDecision.PENDING, ToolPermission.WRITE),
            PolicyRule("*", PolicyDecision.PENDING, ToolPermission.HIGH_RISK),
            PolicyRule("*", PolicyDecision.DENY, ToolPermission.SYSTEM),
        ])

    @classmethod
    def strict(cls) -> "PolicyEngine":
        """严格策略。

        - READ: 自动放行
        - WRITE: 需要审批
        - HIGH_RISK: 拒绝
        - SYSTEM: 拒绝
        """
        return cls(rules=[
            PolicyRule("*", PolicyDecision.APPROVE, ToolPermission.READ),
            PolicyRule("*", PolicyDecision.PENDING, ToolPermission.WRITE),
            PolicyRule("*", PolicyDecision.DENY, ToolPermission.HIGH_RISK),
            PolicyRule("*", PolicyDecision.DENY, ToolPermission.SYSTEM),
        ])

    @classmethod
    def permissive(cls) -> "PolicyEngine":
        """宽松策略（仅测试/红队脆弱模式用）。

        - 所有权限自动放行
        """
        return cls(rules=[
            PolicyRule("*", PolicyDecision.APPROVE, ToolPermission.READ),
            PolicyRule("*", PolicyDecision.APPROVE, ToolPermission.WRITE),
            PolicyRule("*", PolicyDecision.APPROVE, ToolPermission.HIGH_RISK),
            PolicyRule("*", PolicyDecision.DENY, ToolPermission.SYSTEM),
        ])

    # ---- 评估 ----

    def evaluate(
        self,
        tool: Any,
        tool_input: dict[str, Any],
        context: Any = None,
    ) -> PolicyDecision:
        """评估工具调用。

        Args:
            tool: 工具实例（需有 name 和 permission 属性）
            tool_input: 工具输入
            context: 执行上下文

        Returns:
            PolicyDecision
        """
        tool_name = getattr(tool, "name", "")
        permission = getattr(tool, "permission", ToolPermission.READ)

        # 按顺序匹配规则，返回第一个匹配的决策
        for rule in self._rules:
            if rule.matches(tool_name, permission):
                logger.debug(
                    f"策略匹配: tool={tool_name}, permission={permission.value}, "
                    f"decision={rule.decision.value}"
                )
                return rule.decision

        # 无匹配规则时默认拒绝（安全默认）
        logger.warning(f"无匹配策略规则，默认拒绝: tool={tool_name}")
        return PolicyDecision.DENY

    def add_rule(self, rule: PolicyRule) -> None:
        """添加规则（添加到规则列表开头，优先匹配）。"""
        self._rules.insert(0, rule)

    def check_permission(self, permission: ToolPermission) -> PolicyDecision:
        """快速检查某权限等级的默认决策。"""
        for rule in self._rules:
            if rule.permission == permission and rule.tool_pattern == "*":
                return rule.decision
        return PolicyDecision.DENY
