"""状态管理数据模型（SQLModel）。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    """pydantic v2 要求 tz-aware datetime。"""
    return datetime.now(timezone.utc)


# ============================================================
#  核心实体
# ============================================================

class TaskStatus(str, Enum):
    """任务状态。"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class Task(SQLModel, table=True):
    """工程任务。"""
    __tablename__ = "tasks"

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    description: str = ""
    status: TaskStatus = Field(default=TaskStatus.PENDING)
    priority: str = "medium"
    source_issue_key: str = ""

    # 关联 ID
    workflow_run_id: Optional[int] = Field(default=None, foreign_key="workflow_runs.id")

    # 时间
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None

    # 结果
    output_summary: str = ""
    artifacts: str = ""  # JSON 字符串存储产物列表


class WorkflowRun(SQLModel, table=True):
    """工作流运行记录。"""
    __tablename__ = "workflow_runs"

    id: Optional[int] = Field(default=None, primary_key=True)
    workflow_name: str
    status: TaskStatus = Field(default=TaskStatus.PENDING)
    current_stage: str = ""

    # 任务关联
    task_id: Optional[int] = None

    # 上下文快照（JSON 字符串）
    input_context: str = ""
    final_context: str = ""

    # 评估
    total_test_count: int = 0
    passed_test_count: int = 0
    security_score: float = 0.0
    quality_score: float = 0.0

    # 时间
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


# ============================================================
#  测试
# ============================================================

class TestCase(SQLModel, table=True):
    """测试用例。"""
    __tablename__ = "test_cases"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    description: str = ""
    type: str = "unit"  # unit / integration / e2e / security
    priority: str = "medium"
    status: str = "active"  # active / disabled

    task_id: Optional[int] = Field(default=None, foreign_key="tasks.id")
    workflow_run_id: Optional[int] = None

    created_at: datetime = Field(default_factory=datetime.utcnow)


class TestRun(SQLModel, table=True):
    """测试运行记录。"""
    __tablename__ = "test_runs"

    id: Optional[int] = Field(default=None, primary_key=True)
    workflow_run_id: Optional[int] = None
    test_type: str = "unit"
    total: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    duration_seconds: float = 0.0
    report_path: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
#  评估
# ============================================================

class EvaluationRun(SQLModel, table=True):
    """评估运行。"""
    __tablename__ = "evaluation_runs"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    type: str = "quality"  # quality / security / regression
    status: TaskStatus = Field(default=TaskStatus.PENDING)
    total_cases: int = 0
    passed_cases: int = 0
    score: float = 0.0

    workflow_run_id: Optional[int] = None
    task_id: Optional[int] = None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


# ============================================================
#  安全
# ============================================================

class SecurityEvent(SQLModel, table=True):
    """安全事件。"""
    __tablename__ = "security_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    event_type: str  # injection_detected / policy_violation / approval_request / ...
    severity: str = "medium"  # low / medium / high / critical
    description: str = ""
    source: str = ""  # 来源模块：input_security / policy_engine / output_guard / ...

    user_id: str = ""
    session_id: str = ""
    trace_id: str = ""

    # 关联
    workflow_run_id: Optional[int] = None
    task_id: Optional[int] = None

    # 详情（JSON）
    details: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)


class ApprovalRequest(SQLModel, table=True):
    """审批请求。"""
    __tablename__ = "approval_requests"

    id: Optional[int] = Field(default=None, primary_key=True)
    request_type: str  # tool_call / stage_gate / deployment
    status: str = "pending"  # pending / approved / rejected / expired

    requester: str = ""
    approver: str = ""

    # 详情
    description: str = ""
    resource: str = ""
    risk_level: str = "medium"

    # 关联
    workflow_run_id: Optional[int] = None
    task_id: Optional[int] = None
    tool_call_id: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)
    resolved_at: Optional[datetime] = None


# ============================================================
#  可观测性
# ============================================================

class TraceRecord(SQLModel, table=True):
    """追踪记录。"""
    __tablename__ = "trace_records"

    id: Optional[int] = Field(default=None, primary_key=True)
    trace_id: str = ""
    workflow_id: str = ""
    session_id: str = ""
    user_id: str = ""

    trace_type: str = ""  # llm_call / tool_call / agent_step / ...
    status: str = "success"  # success / failed / blocked

    duration_ms: float = 0.0
    input_snapshot: str = ""
    output_snapshot: str = ""
    metadata_json: str = ""

    created_at: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
#  文档索引
# ============================================================

class DocumentIndex(SQLModel, table=True):
    """文档索引记录。"""
    __tablename__ = "document_indices"

    id: Optional[int] = Field(default=None, primary_key=True)
    document_id: str = ""
    source: str = ""  # jira / confluence / code / manual
    title: str = ""
    url: str = ""
    chunk_count: int = 0
    status: str = "active"  # active / archived / deleted

    last_synced_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# ============================================================
#  多租户（SaaS）
# ============================================================

class Tenant(SQLModel, table=True):
    """租户（组织）。"""
    __tablename__ = "tenants"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    slug: str = ""  # 唯一标识，如 "demo" / "acme"
    plan: str = "free"  # free / pro / enterprise

    # 配额（按月）
    monthly_token_quota: int = 0  # 0 = 不限
    monthly_workflow_quota: int = 0  # 0 = 不限

    # BYOK：租户自带 LLM 凭证（加密存储在 tenant_configs）
    llm_api_key_encrypted: str = ""

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class User(SQLModel, table=True):
    """用户（替代原硬编码 _DEFAULT_USERS）。"""
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = ""
    email: str = ""
    display_name: str = ""
    hashed_password: str = ""
    role: str = "viewer"  # admin / developer / viewer

    # 所属租户（用户可被邀请进多个租户，这里记录主租户）
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id")

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class TenantMember(SQLModel, table=True):
    """租户成员关系（多对多）。"""
    __tablename__ = "tenant_members"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id")
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    role: str = "member"  # owner / admin / member / viewer

    created_at: datetime = Field(default_factory=_utcnow)


class TenantConfig(SQLModel, table=True):
    """租户级配置（运行时化，替代静态 config.yaml 的部分值）。

    key 形如 "llm.base_url" / "jira.api_token" / "observability.langfuse.secret_key"，
    value_encrypted 为加密后的值（敏感凭证），value_plain 为非敏感明文。
    """
    __tablename__ = "tenant_configs"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id")
    key: str = ""
    value_plain: str = ""
    value_encrypted: str = ""
    is_secret: bool = False

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


# ============================================================
#  用量台账与配额
# ============================================================

class UsageLedger(SQLModel, table=True):
    """用量台账（按租户按日聚合 token / 成本 / 工作流次数）。"""
    __tablename__ = "usage_ledger"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id")
    date: datetime = Field(default_factory=_utcnow)

    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    workflow_runs: int = 0

    created_at: datetime = Field(default_factory=_utcnow)


# ============================================================
#  记忆系统（Hermes 方案 C 原生复刻）
# ============================================================

class UserMemory(SQLModel, table=True):
    """调用者记忆（跨会话偏好/事实/教训）。

    kind:
      - preference: 用户偏好（沟通风格、默认参数）
      - fact: 关于项目/环境的事实
      - lesson: 从过去交互中学到的教训
    """
    __tablename__ = "user_memories"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: str = ""
    tenant_id: Optional[int] = None

    content: str = ""
    kind: str = "preference"  # preference / fact / lesson
    importance: int = 1  # 1~5
    embedding: str = ""  # JSON 数组（可选，用于语义召回）

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    expires_at: Optional[datetime] = None


# ============================================================
#  工作流 Checkpoint 与可恢复
# ============================================================

class WorkflowCheckpoint(SQLModel, table=True):
    """工作流 checkpoint：每个 phase 完成后序列化 state，支持续跑。"""
    __tablename__ = "workflow_checkpoints"

    id: Optional[int] = Field(default=None, primary_key=True)
    workflow_run_id: Optional[int] = Field(default=None, foreign_key="workflow_runs.id")
    phase: str = ""  # 已完成的 phase 名
    state_json: str = ""  # 序列化的 WorkflowContext
    summary: str = ""  # 人类可读摘要

    created_at: datetime = Field(default_factory=_utcnow)


# ============================================================
#  Demo 资源台账：记录工作流在外部系统创建的对象，供 admin 清理
# ============================================================

class DemoResource(SQLModel, table=True):
    """工作流在外部系统（Jira/Confluence/workspace 等）创建的对象台账。

    admin 可以据此一键删除 demo 租户在外部系统留下的垃圾数据。
    """
    __tablename__ = "demo_resources"

    id: Optional[int] = Field(default=None, primary_key=True)
    workflow_id: str = ""          # 所属工作流 wf_xxx
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id")
    # jira_issue / confluence_page / workspace_dir / langfuse_trace
    resource_type: str = ""
    # 外部 ID：Jira issue key (AN-331) / Confluence page id (55771188) / 目录名
    external_id: str = ""
    url: str = ""                   # 可点击的跳转链接
    summary: str = ""              # 人类可读摘要

    deleted: bool = False           # 是否已被 admin 清理
    delete_error: str = ""          # 删除失败时的错误信息

    created_at: datetime = Field(default_factory=_utcnow)
    deleted_at: Optional[datetime] = None
