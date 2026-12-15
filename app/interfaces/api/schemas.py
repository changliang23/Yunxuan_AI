"""API 请求/响应 Pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ============================================================
#  通用响应
# ============================================================

class ApiResponse(BaseModel):
    """标准 API 响应包装。"""
    code: int = 0
    message: str = "success"
    data: Optional[Any] = None


class PaginationQuery(BaseModel):
    """分页查询参数。"""
    page: int = Field(1, ge=1, description="页码")
    page_size: int = Field(20, ge=1, le=100, description="每页数量")


class PaginatedResponse(BaseModel):
    """分页响应。"""
    items: list[Any]
    total: int
    page: int
    page_size: int


# ============================================================
#  工作流
# ============================================================

class WorkflowStartRequest(BaseModel):
    """启动工作流请求。"""
    requirement: str = Field(..., description="需求描述", min_length=1)
    workspace_dir: str = Field("workspace", description="输出目录")
    skip_development: bool = Field(True, description="是否跳过开发阶段")
    auto_approve: bool = Field(False, description="自动通过所有 HITL 节点")
    hitl_checkpoints: list[str] | None = Field(
        None,
        description="人工检查点列表 (H1_REQUIREMENT, H2_DECOMPOSITION, H3_TEST_CASES, H4_FINAL)",
    )


class WorkflowStartResponse(BaseModel):
    """启动工作流响应。"""
    task_id: str
    status: str
    requirement_preview: str


class WorkflowStatusResponse(BaseModel):
    """工作流状态响应。"""
    task_id: str
    status: str  # running | paused | completed | failed
    current_stage: str | None
    stages_completed: list[str]
    total_time_ms: float | None
    success: bool | None
    error: str | None
    overall_score: float | None
    hitl_pending: str | None  # 当前等待的 HITL 检查点


class WorkflowApproveRequest(BaseModel):
    """HITL 人工审批请求。"""
    approved: bool
    comment: str = ""


class WorkflowArtifact(BaseModel):
    """工作流产物。"""
    stage: str
    status: str
    details: dict[str, Any]


class WorkflowResultResponse(BaseModel):
    """工作流结果响应。"""
    task_id: str
    success: bool
    overall_score: float
    total_time_ms: float
    stages_completed: list[str]
    artifacts: dict[str, Any]
    error: str | None


class WorkflowListResponse(BaseModel):
    """工作流列表。"""
    workflows: list[dict[str, Any]]
    total: int


# ============================================================
#  Agent
# ============================================================

class AgentChatRequest(BaseModel):
    """Agent 对话请求。"""
    agent: str = Field(..., description="Agent 名称")
    message: str = Field(..., description="用户消息")
    session_id: str | None = Field(None, description="会话 ID（用于多轮对话）")
    context: dict[str, Any] | None = None


class AgentChatResponse(BaseModel):
    """Agent 对话响应。"""
    agent: str
    session_id: str
    response: str
    tool_calls: list[dict[str, Any]]
    tokens_used: int


class AgentInfo(BaseModel):
    """Agent 信息。"""
    name: str
    role: str
    description: str
    responsibilities: list[str]
    tools: list[str]


# ============================================================
#  工具
# ============================================================

class ToolInfo(BaseModel):
    """工具信息。"""
    name: str
    description: str
    permission: str  # READ | WRITE | HIGH_RISK | SYSTEM
    category: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class ToolExecuteRequest(BaseModel):
    """工具执行请求。"""
    tool_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    user_id: str = "api-user"
    session_id: str | None = None


class ToolExecuteResponse(BaseModel):
    """工具执行响应。"""
    tool_name: str
    success: bool
    result: Any
    execution_time_ms: float
    error: str | None


# ============================================================
#  评估
# ============================================================

class EvaluationRequest(BaseModel):
    """评估请求。"""
    level: str = Field("L2", description="评估级别: L1 | L2 | L3")
    target: str = Field("", description="评估目标（项目路径或数据集）")
    workflow_id: str = Field("", description="按工作流评估时传入工作流 ID；为空则评估全平台")
    metrics: list[str] | None = Field(None, description="评估指标，None 表示全部")


class EvaluationResponse(BaseModel):
    """评估响应。"""
    eval_id: str
    level: str
    target: str = ""
    status: str
    metrics: dict[str, Any]
    overall_score: float
    summary: str
    categories: dict[str, float] = Field(default_factory=dict)
    total_items: int = 0
    passed_items: int = 0
    failed_items: int = 0
    started_at: str = ""
    duration_sec: float = 0.0


class HierarchicalEvaluationResponse(BaseModel):
    """分级评估总览。"""
    L1: dict[str, Any]  # 冒烟测试
    L2: dict[str, Any]  # 质量评测
    L3: dict[str, Any]  # 综合深度评估


# ============================================================
#  集成
# ============================================================

class IntegrationStatus(BaseModel):
    """集成状态。"""
    name: str
    enabled: bool
    connected: bool
    config: dict[str, Any]


class JiraIssueCreateRequest(BaseModel):
    """创建 Jira Issue 请求。"""
    project: str
    summary: str
    description: str = ""
    issue_type: str = "Story"
    priority: str = "Medium"
    labels: list[str] = Field(default_factory=list)


class JiraIssueResponse(BaseModel):
    """Jira Issue 响应。"""
    key: str
    url: str | None
    summary: str
    status: str


class ConfluencePageRequest(BaseModel):
    """Confluence 页面请求。"""
    space: str
    title: str
    content: str
    parent_page_id: str | None = None


class ConfluencePageResponse(BaseModel):
    """Confluence 页面响应。"""
    page_id: str
    title: str
    url: str | None
    space: str


# ============================================================
#  可观测性
# ============================================================

class TraceQuery(BaseModel):
    """链路查询。"""
    trace_id: str | None = None
    session_id: str | None = None
    workflow_id: str | None = None
    user_id: str | None = None
    limit: int = 20
    since: datetime | None = None


class SpanInfo(BaseModel):
    """Span 信息。"""
    span_id: str
    trace_id: str
    name: str
    status: str
    duration_ms: float
    attributes: dict[str, Any]
    started_at: datetime


class MetricsResponse(BaseModel):
    """指标响应。"""
    total_requests: int
    total_tokens: int
    avg_latency_ms: float
    error_rate: float
    workflow_success_rate: float
    tool_execution_count: int


class LogQuery(BaseModel):
    """日志查询。"""
    level: str = "INFO"
    keyword: str | None = None
    trace_id: str | None = None
    limit: int = 100
