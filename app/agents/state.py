"""Agent 状态定义 —— Typed State for LangGraph。

设计原则：
- 所有 Agent 间通信使用强类型 Pydantic 模型，不传递自由自然语言
- 每个 Specialist 有自己的子状态
- AgentState 是顶层状态，由 Supervisor 管理
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# ============================================================
#  子状态（各 Specialist 专属）
# ============================================================

class RequirementState(BaseModel):
    """需求分析阶段状态。"""
    raw_requirement: str = ""
    structured_requirements: list[dict[str, Any]] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    technical_constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    task_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    confidence_score: float = 0.0
    completed: bool = False


class DeveloperState(BaseModel):
    """开发阶段状态。"""
    design_doc: str = ""
    code_files: list[dict[str, str]] = Field(default_factory=list)
    file_count: int = 0
    total_lines: int = 0
    architecture_summary: str = ""
    completed: bool = False


class TesterState(BaseModel):
    """测试阶段状态。"""
    test_plan: str = ""
    test_cases: list[dict[str, Any]] = Field(default_factory=list)
    test_count: int = 0
    passed_count: int = 0
    failed_count: int = 0
    test_report: str = ""
    coverage: float = 0.0
    completed: bool = False


class DebuggerState(BaseModel):
    """调试阶段状态。"""
    bugs_found: list[dict[str, Any]] = Field(default_factory=list)
    fixes_applied: list[dict[str, Any]] = Field(default_factory=list)
    fix_iterations: int = 0
    remaining_issues: int = 0
    completed: bool = False


class EvaluatorState(BaseModel):
    """评估阶段状态。"""
    quality_score: float = 0.0
    security_score: float = 0.0
    performance_score: float = 0.0
    maintainability_score: float = 0.0
    overall_score: float = 0.0
    evaluation_report: str = ""
    golden_cases_passed: int = 0
    golden_cases_total: int = 0
    regression_detected: bool = False
    completed: bool = False


class SecurityState(BaseModel):
    """安全审核阶段状态。"""
    vulnerabilities_found: list[dict[str, Any]] = Field(default_factory=list)
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    security_report: str = ""
    injection_tests_passed: bool = False
    policy_compliance: bool = False
    completed: bool = False


class ReleaseState(BaseModel):
    """发布阶段状态。"""
    release_notes: str = ""
    version: str = ""
    changelog: str = ""
    git_branch: str = ""
    git_commit: str = ""
    ci_pipeline_status: str = ""
    deployment_status: str = ""
    completed: bool = False


# ============================================================
#  顶层状态
# ============================================================

class AgentState(BaseModel):
    """顶层 Agent 状态。

    Supervisor 管理整个生命周期，按阶段流转。
    """
    # 基础信息
    task_id: str = ""
    session_id: str = ""
    user_id: str = ""
    user_request: str = ""

    # 当前阶段
    current_stage: str = "requirement"  # requirement / developer / tester / debugger / evaluator / security / release / done
    stage_history: list[str] = Field(default_factory=list)

    # 迭代控制
    iteration_count: int = 0
    max_iterations: int = 10

    # 子状态（各阶段填充）
    requirement: RequirementState = Field(default_factory=RequirementState)
    developer: DeveloperState = Field(default_factory=DeveloperState)
    tester: TesterState = Field(default_factory=TesterState)
    debugger: DebuggerState = Field(default_factory=DebuggerState)
    evaluator: EvaluatorState = Field(default_factory=EvaluatorState)
    security: SecurityState = Field(default_factory=SecurityState)
    release: ReleaseState = Field(default_factory=ReleaseState)

    # 全局结果
    final_answer: str = ""
    status: str = "in_progress"  # in_progress / completed / failed / blocked
    error: str = ""

    # 审批状态
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    approved_checkpoints: list[str] = Field(default_factory=list)

    # 工具调用记录
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    tool_results: list[dict[str, Any]] = Field(default_factory=list)

    # 上下文（RAG 检索结果等）
    context_chunks: list[dict[str, Any]] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典（供 LangGraph 使用）。"""
        return self.model_dump()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentState":
        """从字典创建。"""
        return cls(**data)

    def advance_stage(self, next_stage: str) -> None:
        """推进到下一阶段。"""
        self.stage_history.append(self.current_stage)
        self.current_stage = next_stage
        self.iteration_count += 1
