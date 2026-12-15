"""Trajectory Analyzer —— Agent 轨迹质量分析器。

对 Agent 的执行轨迹（Trajectory）进行质量评估，识别低效路径、
重复工具调用、不必要的步骤等问题，帮助优化 Agent 决策质量。

核心分析维度：
- 路径效率：完成任务需要多少步？是否走了弯路？
- 工具使用：工具调用的准确率、重复率、有效性
- 资源消耗：LLM 调用次数、Token 消耗估算
- 决策质量：是否有无效循环、自我修正能力如何
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.logging_config import get_logger
from app.models.base import PlatformBaseModel

from .tracer import TraceSpan

logger = get_logger(__name__)


# ============================================================
#  分析结果数据模型
# ============================================================

class TrajectoryIssue(PlatformBaseModel):
    """轨迹中发现的问题。"""
    type: str  # redundant_tool_call / loop_pattern / slow_step / etc.
    severity: str  # info / warning / critical
    description: str
    span_id: str = ""
    evidence: str = ""


class TrajectoryMetrics(PlatformBaseModel):
    """轨迹指标集合。"""
    # 步数统计
    total_steps: int = 0
    llm_call_count: int = 0
    tool_call_count: int = 0
    tool_success_count: int = 0
    rag_query_count: int = 0
    error_count: int = 0

    # 效率指标
    total_duration_ms: float = 0.0
    avg_step_duration_ms: float = 0.0
    slowest_step_name: str = ""
    slowest_step_duration_ms: float = 0.0

    # 工具质量
    tool_success_rate: float = 0.0
    redundant_tool_calls: int = 0  # 重复调用相同工具相同参数
    unique_tools_used: int = 0

    # 决策质量
    self_correction_count: int = 0  # 自我修正次数（失败后重试成功）
    loop_detected: bool = False  # 是否检测到循环模式
    loop_count: int = 0

    # 估算成本
    estimated_input_tokens: int = 0
    estimated_output_tokens: int = 0
    estimated_total_tokens: int = 0


class TrajectoryAnalysisResult(PlatformBaseModel):
    """轨迹分析结果。"""
    trace_id: str = ""
    overall_quality_score: float = 0.0  # 0~1
    efficiency_score: float = 0.0
    tool_quality_score: float = 0.0
    decision_quality_score: float = 0.0
    cost_efficiency_score: float = 0.0

    metrics: TrajectoryMetrics = field(default_factory=TrajectoryMetrics)
    issues: list[TrajectoryIssue] = []
    suggestions: list[str] = []

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "overall_score": self.overall_quality_score,
            "efficiency_score": self.efficiency_score,
            "tool_quality_score": self.tool_quality_score,
            "decision_quality_score": self.decision_quality_score,
            "total_steps": self.metrics.total_steps,
            "llm_calls": self.metrics.llm_call_count,
            "tool_calls": self.metrics.tool_call_count,
            "tool_success_rate": self.metrics.tool_success_rate,
            "issues_count": len(self.issues),
            "estimated_tokens": self.metrics.estimated_total_tokens,
        }


# ============================================================
#  轨迹分析器
# ============================================================

class TrajectoryAnalyzer:
    """Agent 轨迹质量分析器。

    输入：一组 TraceSpan（通常是同一个 trace_id 的所有 span）
    输出：轨迹质量评分 + 问题列表 + 优化建议
    """

    def __init__(self, *, token_per_llm_call_est: tuple[int, int] = (500, 200)):
        """
        Args:
            token_per_llm_call_est: 每次 LLM 调用的估算 Token 数 (input, output)
        """
        self._est_input_tokens, self._est_output_tokens = token_per_llm_call_est

    # ---- 主入口 ----

    def analyze(self, spans: list[TraceSpan]) -> TrajectoryAnalysisResult:
        """分析一组 span，返回质量评估结果。"""
        if not spans:
            return TrajectoryAnalysisResult(
                overall_quality_score=0.0,
                issues=[TrajectoryIssue(
                    type="empty_trajectory",
                    severity="warning",
                    description="轨迹为空，没有可分析的 span",
                )],
                suggestions=["没有轨迹数据，检查 Tracer 是否正确启用"],
            )

        metrics = self._compute_metrics(spans)
        issues = self._detect_issues(spans, metrics)
        scores = self._compute_scores(metrics, issues)
        suggestions = self._generate_suggestions(metrics, issues, scores)

        trace_id = spans[0].trace_id if spans else ""
        overall = round(sum(scores.values()) / len(scores), 3) if scores else 0.0

        return TrajectoryAnalysisResult(
            trace_id=trace_id,
            overall_quality_score=overall,
            efficiency_score=scores["efficiency"],
            tool_quality_score=scores["tool_quality"],
            decision_quality_score=scores["decision_quality"],
            cost_efficiency_score=scores["cost_efficiency"],
            metrics=metrics,
            issues=issues,
            suggestions=suggestions,
        )

    # ---- 指标计算 ----

    def _compute_metrics(self, spans: list[TraceSpan]) -> TrajectoryMetrics:
        m = TrajectoryMetrics()
        tool_call_names: list[str] = []
        tool_call_failed = set()
        tool_call_success = set()

        for span in spans:
            m.total_steps += 1
            m.total_duration_ms += span.duration_ms

            if span.span_type == "llm_call":
                m.llm_call_count += 1
            elif span.span_type == "tool_call":
                m.tool_call_count += 1
                tool_call_names.append(span.name)
                if span.status == "success":
                    m.tool_success_count += 1
                    tool_call_success.add(span.name)
                else:
                    tool_call_failed.add(span.name)
            elif span.span_type == "rag_query":
                m.rag_query_count += 1
            elif span.span_type == "error":
                m.error_count += 1

            # 最慢步骤
            if span.duration_ms > m.slowest_step_duration_ms:
                m.slowest_step_duration_ms = span.duration_ms
                m.slowest_step_name = span.name

        # 平均时长
        m.avg_step_duration_ms = m.total_duration_ms / m.total_steps if m.total_steps > 0 else 0

        # 工具成功率
        m.tool_success_rate = (
            m.tool_success_count / m.tool_call_count if m.tool_call_count > 0 else 1.0
        )

        # 重复工具调用检测（相同工具名调用超过 3 次算冗余）
        from collections import Counter
        name_counts = Counter(tool_call_names)
        m.redundant_tool_calls = sum(
            count - 2 for name, count in name_counts.items() if count > 2
        )
        m.unique_tools_used = len(name_counts)

        # 自我修正：先失败后成功的工具
        m.self_correction_count = len(tool_call_failed & tool_call_success)

        # 循环检测：连续重复相同的 agent_step 模式
        agent_steps = [s.name for s in spans if s.span_type == "agent_step"]
        m.loop_count = self._detect_loops(agent_steps)
        m.loop_detected = m.loop_count > 0

        # Token 估算
        m.estimated_input_tokens = m.llm_call_count * self._est_input_tokens
        m.estimated_output_tokens = m.llm_call_count * self._est_output_tokens
        m.estimated_total_tokens = m.estimated_input_tokens + m.estimated_output_tokens

        return m

    @staticmethod
    def _detect_loops(sequence: list[str]) -> int:
        """检测序列中的循环模式（简单的重复子串检测）。"""
        if len(sequence) < 4:
            return 0
        loops = 0
        # 检查长度 2~4 的重复模式
        for pattern_len in range(2, 5):
            for i in range(len(sequence) - pattern_len * 2 + 1):
                pattern = sequence[i:i + pattern_len]
                # 看后面是否重复
                repeats = 0
                j = i + pattern_len
                while j + pattern_len <= len(sequence) and sequence[j:j + pattern_len] == pattern:
                    repeats += 1
                    j += pattern_len
                if repeats >= 2:
                    loops += repeats
        return loops

    # ---- 问题检测 ----

    def _detect_issues(self, spans: list[TraceSpan], metrics: TrajectoryMetrics) -> list[TrajectoryIssue]:
        issues: list[TrajectoryIssue] = []

        # 1. 工具成功率过低
        if metrics.tool_call_count > 0 and metrics.tool_success_rate < 0.7:
            issues.append(TrajectoryIssue(
                type="low_tool_success_rate",
                severity="warning" if metrics.tool_success_rate >= 0.5 else "critical",
                description=f"工具调用成功率仅 {metrics.tool_success_rate:.0%}，低于 70% 阈值",
                evidence=f"success={metrics.tool_success_count}, total={metrics.tool_call_count}",
            ))

        # 2. 重复工具调用
        if metrics.redundant_tool_calls > 0:
            issues.append(TrajectoryIssue(
                type="redundant_tool_calls",
                severity="info" if metrics.redundant_tool_calls <= 2 else "warning",
                description=f"检测到 {metrics.redundant_tool_calls} 次冗余工具调用（相同工具重复调用超过 2 次）",
                evidence=f"unique_tools={metrics.unique_tools_used}, total_calls={metrics.tool_call_count}",
            ))

        # 3. 循环模式
        if metrics.loop_detected:
            issues.append(TrajectoryIssue(
                type="loop_pattern",
                severity="warning" if metrics.loop_count <= 2 else "critical",
                description=f"检测到 {metrics.loop_count} 处循环决策模式，Agent 可能陷入死循环",
                evidence=f"loop_count={metrics.loop_count}",
            ))

        # 4. 步骤过多
        if metrics.total_steps > 30:
            issues.append(TrajectoryIssue(
                type="too_many_steps",
                severity="info",
                description=f"轨迹包含 {metrics.total_steps} 个步骤，路径可能过长",
                evidence=f"total_steps={metrics.total_steps}",
            ))

        # 5. 错误率高
        error_rate = metrics.error_count / metrics.total_steps if metrics.total_steps > 0 else 0
        if error_rate > 0.1:
            issues.append(TrajectoryIssue(
                type="high_error_rate",
                severity="critical",
                description=f"错误率 {error_rate:.0%}，超过 10% 阈值",
                evidence=f"errors={metrics.error_count}, total={metrics.total_steps}",
            ))

        # 6. 单步耗时过长
        if metrics.slowest_step_duration_ms > 30000:  # 30 秒
            slow_span = next(
                (s for s in spans if s.duration_ms == metrics.slowest_step_duration_ms), None
            )
            issues.append(TrajectoryIssue(
                type="slow_step",
                severity="warning",
                description=f"步骤 '{metrics.slowest_step_name}' 耗时 {metrics.slowest_step_duration_ms/1000:.1f}s，超过 30s 阈值",
                span_id=slow_span.span_id if slow_span else "",
                evidence=f"duration_ms={metrics.slowest_step_duration_ms}",
            ))

        # 7. RAG 查询过多
        if metrics.rag_query_count >= 5:
            issues.append(TrajectoryIssue(
                type="excessive_rag_queries",
                severity="info",
                description=f"RAG 查询次数达到 {metrics.rag_query_count} 次，可能检索质量需要优化",
                evidence=f"rag_queries={metrics.rag_query_count}",
            ))

        return issues

    # ---- 评分计算 ----

    def _compute_scores(
        self, metrics: TrajectoryMetrics, issues: list[TrajectoryIssue]
    ) -> dict[str, float]:
        scores: dict[str, float] = {}

        # 1. 效率分（步数越少、越快分越高）
        step_penalty = max(0.0, (metrics.total_steps - 10) / 50)  # 10步内不扣分
        speed_penalty = max(0.0, min(1.0, metrics.avg_step_duration_ms / 10000))
        scores["efficiency"] = round(max(0.0, 1.0 - step_penalty * 0.5 - speed_penalty * 0.3), 3)

        # 2. 工具质量分
        tool_base = metrics.tool_success_rate if metrics.tool_call_count > 0 else 1.0
        redundancy_penalty = min(1.0, metrics.redundant_tool_calls / 10)
        scores["tool_quality"] = round(max(0.0, tool_base * (1 - redundancy_penalty * 0.3)), 3)

        # 3. 决策质量分
        loop_penalty = min(1.0, metrics.loop_count / 5) if metrics.loop_detected else 0
        error_penalty = min(1.0, metrics.error_count / 5)
        correction_bonus = min(0.2, metrics.self_correction_count * 0.05)  # 自我修正加分
        scores["decision_quality"] = round(
            max(0.0, min(1.0, 1.0 - loop_penalty * 0.5 - error_penalty * 0.3 + correction_bonus)), 3
        )

        # 4. 成本效率分（Token 越少分越高）
        token_penalty = min(1.0, metrics.estimated_total_tokens / 50000)
        scores["cost_efficiency"] = round(max(0.0, 1.0 - token_penalty), 3)

        return scores

    # ---- 优化建议 ----

    def _generate_suggestions(
        self,
        metrics: TrajectoryMetrics,
        issues: list[TrajectoryIssue],
        scores: dict[str, float],
    ) -> list[str]:
        suggestions: list[str] = []

        # 根据低分维度给出建议
        if scores.get("efficiency", 1.0) < 0.7:
            suggestions.append("路径效率较低，建议优化 Prompt 以减少不必要的中间步骤")

        if scores.get("tool_quality", 1.0) < 0.7:
            if metrics.tool_success_rate < 0.8:
                suggestions.append("工具调用成功率低，建议检查工具参数校验和错误处理")
            if metrics.redundant_tool_calls > 0:
                suggestions.append("存在重复工具调用，建议在 Prompt 中指导 Agent 合并相似查询")

        if scores.get("decision_quality", 1.0) < 0.7:
            if metrics.loop_detected:
                suggestions.append("检测到决策循环，建议增加最大步数限制或优化问题拆解策略")
            if metrics.error_count > 0:
                suggestions.append("错误率较高，建议增强错误恢复机制和容错 Prompt")

        if scores.get("cost_efficiency", 1.0) < 0.7:
            suggestions.append("Token 消耗较高，建议优化 Prompt 长度和上下文管理")

        if metrics.rag_query_count >= 5:
            suggestions.append("RAG 查询次数偏多，建议优化检索策略（如合并查询、提高单次检索质量）")

        if metrics.self_correction_count > 0:
            suggestions.append(
                f"Agent 有 {metrics.self_correction_count} 次自我修正，说明具备错误恢复能力"
            )

        if not issues:
            suggestions.append("轨迹质量优秀，没有发现明显问题")

        return suggestions
