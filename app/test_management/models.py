"""测试管理数据模型。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from app.models.base import PlatformBaseModel


# ============================================================
#  枚举
# ============================================================

class TestCaseStatus(str, Enum):
    """测试用例状态。"""
    DRAFT = "draft"
    REVIEW = "review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class ExecutionStatus(str, Enum):
    """测试执行状态。"""
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    ERROR = "error"
    WAIVED = "waived"


class BugStatus(str, Enum):
    """Bug 状态。"""
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"
    REOPENED = "reopened"


class TestPriority(str, Enum):
    """测试优先级。"""
    P1 = "p1"       # 最高
    P2 = "p2"       # 高
    P3 = "p3"       # 中
    P4 = "p4"       # 低
    P5 = "p5"       # 最低


# ============================================================
#  核心模型
# ============================================================

class Product(PlatformBaseModel):
    """产品。"""
    id: int = 0
    name: str
    description: str = ""
    classification: str = ""


class ProductVersion(PlatformBaseModel):
    """产品版本。"""
    id: int = 0
    value: str  # 版本号字符串
    product_id: int = 0
    product_name: str = ""


class Build(PlatformBaseModel):
    """构建版本。"""
    id: int = 0
    name: str
    version_id: int = 0
    version_name: str = ""
    is_active: bool = True


class Component(PlatformBaseModel):
    """组件。"""
    id: int = 0
    name: str
    product_id: int = 0
    initial_owner_id: int = 0


class Category(PlatformBaseModel):
    """测试用例分类。"""
    id: int = 0
    name: str
    product_id: int = 0
    description: str = ""


class TestCase(PlatformBaseModel):
    """测试用例。"""
    id: int = 0
    summary: str
    text: str = ""             # 测试步骤/详情（可含 Markdown）
    status: TestCaseStatus = TestCaseStatus.DRAFT
    priority: TestPriority = TestPriority.P3

    product_id: int = 0
    product_name: str = ""
    category_id: int = 0
    category_name: str = ""
    author_id: int = 0
    author_name: str = ""

    tags: list[str] = []
    components: list[str] = []
    estimated_duration_minutes: int = 0
    extra_data: dict[str, Any] = {}

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TestPlan(PlatformBaseModel):
    """测试计划。"""
    id: int = 0
    name: str
    description: str = ""
    type: str = "Regression"

    product_id: int = 0
    product_name: str = ""
    product_version_id: int = 0
    product_version_name: str = ""

    author_id: int = 0
    author_name: str = ""

    case_count: int = 0
    tags: list[str] = []
    extra_data: dict[str, Any] = {}

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TestRun(PlatformBaseModel):
    """测试运行。"""
    id: int = 0
    summary: str
    notes: str = ""

    plan_id: int = 0
    plan_name: str = ""
    build_id: int = 0
    build_name: str = ""

    manager_id: int = 0
    manager_name: str = ""

    total_cases: int = 0
    passed_count: int = 0
    failed_count: int = 0
    blocked_count: int = 0
    skipped_count: int = 0

    start_date: Optional[datetime] = None
    stop_date: Optional[datetime] = None
    extra_data: dict[str, Any] = {}


class TestExecution(PlatformBaseModel):
    """测试执行记录。"""
    id: int = 0
    case_id: int = 0
    case_summary: str = ""
    run_id: int = 0
    run_summary: str = ""

    status: ExecutionStatus = ExecutionStatus.IDLE
    duration_seconds: float = 0.0
    tested_by: str = ""

    assignee: str = ""
    build_id: int = 0
    build_name: str = ""

    comments: list[str] = []
    links: list[str] = []
    bug_ids: list[str] = []  # 关联的 Bug ID（Jira 或内置）

    start_date: Optional[datetime] = None
    stop_date: Optional[datetime] = None
    extra_data: dict[str, Any] = {}


class Bug(PlatformBaseModel):
    """Bug（缺陷）。"""
    id: int = 0
    external_id: str = ""   # 外部系统 ID（如 Jira key: PAY-123）
    summary: str
    description: str = ""
    status: BugStatus = BugStatus.OPEN
    severity: TestPriority = TestPriority.P3

    source: str = "jira"    # jira / kiwi / github
    project_key: str = ""
    issue_type: str = "Bug"

    reporter: str = ""
    assignee: str = ""

    # 关联的测试执行
    execution_id: int = 0
    case_id: int = 0
    run_id: int = 0

    url: str = ""
    extra_data: dict[str, Any] = {}

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
