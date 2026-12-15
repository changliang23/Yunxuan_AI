"""Yunxuan AI Engineering Platform 异常定义。"""

from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    """错误码枚举。"""

    # 通用 1xxx
    UNKNOWN_ERROR = "E1000"
    CONFIG_ERROR = "E1001"
    VALIDATION_ERROR = "E1002"
    NOT_IMPLEMENTED = "E1003"

    # LLM 2xxx
    LLM_CALL_ERROR = "E2001"
    LLM_TIMEOUT = "E2002"
    LLM_CONFIG_ERROR = "E2003"

    # Tool 3xxx
    TOOL_NOT_FOUND = "E3001"
    TOOL_EXECUTION_ERROR = "E3002"
    TOOL_PERMISSION_DENIED = "E3003"
    TOOL_INPUT_VALIDATION_ERROR = "E3004"
    TOOL_OUTPUT_VALIDATION_ERROR = "E3005"
    TOOL_APPROVAL_REQUIRED = "E3006"

    # RAG / Context 4xxx
    RAG_INDEX_ERROR = "E4001"
    RAG_SEARCH_ERROR = "E4002"
    RAG_DOCUMENT_ERROR = "E4003"

    # Agent 5xxx
    AGENT_RUNTIME_ERROR = "E5001"
    AGENT_MAX_ITERATIONS = "E5002"
    AGENT_STATE_ERROR = "E5003"

    # Security 6xxx
    SECURITY_BLOCKED = "E6001"
    INJECTION_DETECTED = "E6002"
    POLICY_VIOLATION = "E6003"
    SANDBOX_ERROR = "E6004"
    RATE_LIMIT_EXCEEDED = "E6005"

    # Workflow 7xxx
    WORKFLOW_ERROR = "E7001"
    WORKFLOW_CHECKPOINT_BLOCKED = "E7002"
    WORKFLOW_STAGE_FAILED = "E7003"

    # Evaluation 8xxx
    EVALUATION_ERROR = "E8001"
    EVALUATION_RUN_FAILED = "E8002"


class PlatformBaseError(Exception):
    """平台基础异常。"""

    code: ErrorCode = ErrorCode.UNKNOWN_ERROR
    message: str = "未知错误"
    details: dict[str, Any] | None = None

    def __init__(
        self,
        message: str | None = None,
        *,
        code: ErrorCode | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        if code is not None:
            self.code = code
        if message is not None:
            self.message = message
        self.details = details or {}
        super().__init__(self.message)

    def __str__(self) -> str:  # noqa: D401
        base = f"[{self.code.value}] {self.message}"
        if self.details:
            base += f" | details={self.details}"
        return base


# ============================================================
#  配置异常
# ============================================================

class ConfigError(PlatformBaseError):
    """配置错误。"""
    code = ErrorCode.CONFIG_ERROR
    message = "配置错误"


class ValidationError(PlatformBaseError):
    """验证错误。"""
    code = ErrorCode.VALIDATION_ERROR
    message = "数据验证失败"


# ============================================================
#  LLM 异常
# ============================================================

class LLMError(PlatformBaseError):
    """LLM 调用错误基类。"""
    code = ErrorCode.LLM_CALL_ERROR
    message = "LLM 调用错误"


class LLMTimeoutError(LLMError):
    """LLM 超时。"""
    code = ErrorCode.LLM_TIMEOUT
    message = "LLM 调用超时"


# ============================================================
#  Tool 异常
# ============================================================

class ToolError(PlatformBaseError):
    """工具错误基类。"""
    code = ErrorCode.TOOL_EXECUTION_ERROR
    message = "工具执行错误"


class ToolNotFoundError(ToolError):
    """工具不存在。"""
    code = ErrorCode.TOOL_NOT_FOUND
    message = "工具不存在"


class ToolPermissionDeniedError(ToolError):
    """工具权限不足。"""
    code = ErrorCode.TOOL_PERMISSION_DENIED
    message = "工具权限不足"


class ToolInputValidationError(ToolError):
    """工具输入验证失败。"""
    code = ErrorCode.TOOL_INPUT_VALIDATION_ERROR
    message = "工具输入验证失败"


class ToolOutputValidationError(ToolError):
    """工具输出验证失败。"""
    code = ErrorCode.TOOL_OUTPUT_VALIDATION_ERROR
    message = "工具输出验证失败"


class ToolApprovalRequiredError(ToolError):
    """工具需要审批。"""
    code = ErrorCode.TOOL_APPROVAL_REQUIRED
    message = "工具操作需要审批"


# ============================================================
#  RAG 异常
# ============================================================

class RAGError(PlatformBaseError):
    """RAG 错误基类。"""
    code = ErrorCode.RAG_INDEX_ERROR
    message = "RAG 错误"


# ============================================================
#  Agent 异常
# ============================================================

class AgentError(PlatformBaseError):
    """Agent 错误基类。"""
    code = ErrorCode.AGENT_RUNTIME_ERROR
    message = "Agent 运行时错误"


class AgentMaxIterationsError(AgentError):
    """Agent 达到最大迭代次数。"""
    code = ErrorCode.AGENT_MAX_ITERATIONS
    message = "Agent 达到最大迭代次数"


# ============================================================
#  安全异常
# ============================================================

class SecurityError(PlatformBaseError):
    """安全错误基类。"""
    code = ErrorCode.SECURITY_BLOCKED
    message = "安全策略阻止"


class InjectionDetectedError(SecurityError):
    """检测到注入攻击。"""
    code = ErrorCode.INJECTION_DETECTED
    message = "检测到注入攻击"


class PolicyViolationError(SecurityError):
    """策略违规。"""
    code = ErrorCode.POLICY_VIOLATION
    message = "策略违规"


class SandboxError(SecurityError):
    """沙箱错误。"""
    code = ErrorCode.SANDBOX_ERROR
    message = "沙箱执行错误"


class RateLimitExceededError(SecurityError):
    """速率限制超限。"""
    code = ErrorCode.RATE_LIMIT_EXCEEDED
    message = "请求速率超限"


# ============================================================
#  Workflow 异常
# ============================================================

class WorkflowError(PlatformBaseError):
    """工作流错误基类。"""
    code = ErrorCode.WORKFLOW_ERROR
    message = "工作流错误"


class WorkflowCheckpointBlockedError(WorkflowError):
    """人工检查点阻塞。"""
    code = ErrorCode.WORKFLOW_CHECKPOINT_BLOCKED
    message = "人工检查点阻塞，等待审批"


# ============================================================
#  Evaluation 异常
# ============================================================

class EvaluationError(PlatformBaseError):
    """评估错误基类。"""
    code = ErrorCode.EVALUATION_ERROR
    message = "评估错误"
