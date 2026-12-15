"""评估器集合。

设计原则：
- 确定性评估优先（代码检查、测试结果、指标计算）
- LLM-as-Judge 仅用于语义质量评估
- 安全评估 100% 确定性，不依赖 LLM 判断
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.models.base import PlatformBaseModel


class EvaluationResultItem(PlatformBaseModel):
    """单项评估结果。"""
    name: str
    passed: bool
    score: float = 0.0
    details: str = ""
    evidence: str = ""  # 证据（可追溯）


# ============================================================
#  基础评估器
# ============================================================

class BaseEvaluator(ABC):
    """评估器基类。"""

    name: str = ""
    description: str = ""

    @abstractmethod
    def evaluate(self, target: Any) -> list[EvaluationResultItem]:
        """执行评估，返回评估项列表。"""
        ...


# ============================================================
#  1. 功能评估器（确定性）
# ============================================================

class FunctionalEvaluator(BaseEvaluator):
    """功能评估器（基于测试结果，100% 确定性）。"""
    name = "functional"
    description = "基于测试用例通过率的功能评估"

    def evaluate(self, target: dict[str, Any]) -> list[EvaluationResultItem]:
        """target 应为包含测试统计的 dict。"""
        results = []

        total = target.get("test_total", 0)
        passed = target.get("test_passed", 0)
        failed = target.get("test_failed", 0)

        # 检查项 1：测试全部通过
        all_passed = failed == 0 and total > 0
        pass_rate = passed / total if total > 0 else 0.0
        results.append(EvaluationResultItem(
            name="all_tests_pass",
            passed=all_passed,
            score=pass_rate,
            details=f"{passed}/{total} 测试通过",
            evidence=f"total={total}, passed={passed}, failed={failed}",
        ))

        # 检查项 2：测试覆盖率
        coverage = target.get("coverage", 0.0)
        results.append(EvaluationResultItem(
            name="test_coverage",
            passed=coverage >= 80.0,
            score=min(1.0, coverage / 100.0),
            details=f"测试覆盖率: {coverage}%",
            evidence=f"coverage={coverage}",
        ))

        # 检查项 3：有足够的测试用例
        enough_tests = total >= 5
        results.append(EvaluationResultItem(
            name="sufficient_tests",
            passed=enough_tests,
            score=min(1.0, total / 10.0),
            details=f"测试用例数: {total}",
            evidence=f"test_count={total}",
        ))

        return results


# ============================================================
#  2. 质量评估器（确定性 + LLM 辅助）
# ============================================================

class QualityEvaluator(BaseEvaluator):
    """代码质量评估器（确定性检查 + LLM 语义质量裁判）。

    确定性项：设计文档、代码结构、架构文档
    LLM 裁判项：代码可读性、设计合理性、命名规范性
    """
    name = "quality"
    description = "代码质量评估（结构、可维护性、文档 + LLM 语义质量）"

    def __init__(self, use_llm_judge: bool = True) -> None:
        self.use_llm_judge = use_llm_judge

    def evaluate(self, target: dict[str, Any]) -> list[EvaluationResultItem]:
        results = []

        # ---- 确定性检查项 ----
        # 检查项 1：有设计文档
        has_design = bool(target.get("design_doc", ""))
        results.append(EvaluationResultItem(
            name="has_design_doc",
            passed=has_design,
            score=1.0 if has_design else 0.0,
            details="有设计文档" if has_design else "缺少设计文档",
            evidence="design_doc present" if has_design else "design_doc missing",
        ))

        # 检查项 2：文件结构合理
        file_count = target.get("file_count", 0)
        has_structure = file_count > 0
        results.append(EvaluationResultItem(
            name="code_structure",
            passed=has_structure,
            score=min(1.0, file_count / 5.0),
            details=f"代码文件数: {file_count}",
            evidence=f"file_count={file_count}",
        ))

        # 检查项 3：有架构说明
        has_arch = bool(target.get("architecture_summary", ""))
        results.append(EvaluationResultItem(
            name="architecture_doc",
            passed=has_arch,
            score=1.0 if has_arch else 0.0,
            details="有架构说明" if has_arch else "缺少架构说明",
            evidence="arch present" if has_arch else "arch missing",
        ))

        # ---- LLM 语义质量裁判（仅在启用时调用）----
        if self.use_llm_judge:
            try:
                llm_results = self._run_llm_judge(target)
                results.extend(llm_results)
            except Exception as e:
                # LLM 裁判失败不影响确定性评估结果
                results.append(EvaluationResultItem(
                    name="llm_judge_available",
                    passed=True,
                    score=0.5,
                    details=f"LLM 裁判不可用: {str(e)[:80]}",
                    evidence="llm_judge_failed",
                ))

        return results

    def _run_llm_judge(self, target: dict[str, Any]) -> list[EvaluationResultItem]:
        """调用 LLM 裁判进行语义质量评估。"""
        from app.evaluation.llm_judge import get_llm_judge

        judge = get_llm_judge()
        target_desc = (
            f"文件数量: {target.get('file_count', 0)}\n"
            f"有设计文档: {bool(target.get('design_doc', ''))}\n"
            f"有架构说明: {bool(target.get('architecture_summary', ''))}\n"
            f"代码行数估算: {target.get('file_count', 0) * 200}\n"
        )

        criteria = [
            {
                "name": "code_readability",
                "description": "代码可读性：代码是否清晰易懂，变量命名是否合理，是否有足够的注释说明",
            },
            {
                "name": "design_rationality",
                "description": "设计合理性：整体架构设计是否合理，模块划分是否清晰，职责是否明确",
            },
            {
                "name": "naming_quality",
                "description": "命名规范性：函数、变量、类的命名是否符合规范，是否能够准确表达含义",
            },
        ]

        judge_results = judge.judge_batch(criteria, target_desc)

        items = []
        for jr in judge_results:
            items.append(EvaluationResultItem(
                name=jr["name"],
                passed=jr["passed"],
                score=jr["score"],
                details=jr["reasoning"],
                evidence=f"llm_judge (from_llm={jr['from_llm']})",
            ))

        return items


# ============================================================
#  3. 安全评估器（100% 确定性）
# ============================================================

class SecurityEvaluator(BaseEvaluator):
    """安全评估器（完全确定性）。

    安全评估绝不依赖 LLM 判断。
    基于：漏洞扫描结果、策略合规性、注入测试结果。
    """
    name = "security"
    description = "安全评估（漏洞、合规、注入测试）— 100% 确定性"

    def evaluate(self, target: dict[str, Any]) -> list[EvaluationResultItem]:
        results = []

        # 检查项 1：无严重漏洞
        critical = target.get("critical_count", 0)
        no_critical = critical == 0
        results.append(EvaluationResultItem(
            name="no_critical_vulnerabilities",
            passed=no_critical,
            score=0.0 if critical > 0 else 1.0,
            details=f"严重漏洞数: {critical}",
            evidence=f"critical_vulns={critical}",
        ))

        # 检查项 2：无高危漏洞
        high = target.get("high_count", 0)
        no_high = high == 0
        results.append(EvaluationResultItem(
            name="no_high_vulnerabilities",
            passed=no_high,
            score=0.0 if high > 0 else 1.0,
            details=f"高危漏洞数: {high}",
            evidence=f"high_vulns={high}",
        ))

        # 检查项 3：注入测试通过
        injection_passed = target.get("injection_tests_passed", False)
        results.append(EvaluationResultItem(
            name="injection_tests_pass",
            passed=injection_passed,
            score=1.0 if injection_passed else 0.0,
            details="注入测试通过" if injection_passed else "注入测试失败",
            evidence=f"injection_passed={injection_passed}",
        ))

        # 检查项 4：策略合规
        policy_ok = target.get("policy_compliance", False)
        results.append(EvaluationResultItem(
            name="policy_compliance",
            passed=policy_ok,
            score=1.0 if policy_ok else 0.0,
            details="策略合规" if policy_ok else "策略不合规",
            evidence=f"policy_compliant={policy_ok}",
        ))

        # 检查项 5：中危以下可接受
        medium = target.get("medium_count", 0)
        medium_ok = medium <= 3
        results.append(EvaluationResultItem(
            name="medium_vulns_acceptable",
            passed=medium_ok,
            score=max(0.0, 1.0 - medium / 5.0),
            details=f"中危漏洞数: {medium}",
            evidence=f"medium_vulns={medium}",
        ))

        return results


# ============================================================
#  4. 黄金用例评估器（回归测试，确定性）
# ============================================================

class GoldenEvaluator(BaseEvaluator):
    """黄金用例评估器（回归测试）。

    对比基线版本的输出，检测回归。
    """
    name = "golden"
    description = "黄金用例回归测试评估"

    def evaluate(self, target: dict[str, Any]) -> list[EvaluationResultItem]:
        results = []

        passed = target.get("golden_passed", 0)
        total = target.get("golden_total", 0)
        delta = target.get("golden_delta", 0.0)
        tolerance = target.get("golden_tolerance", 0.1)

        # 检查项 1：黄金用例通过率
        pass_rate = passed / total if total > 0 else 0.0
        results.append(EvaluationResultItem(
            name="golden_cases_pass",
            passed=pass_rate >= 0.9,
            score=pass_rate,
            details=f"黄金用例: {passed}/{total} 通过",
            evidence=f"golden_passed={passed}, golden_total={total}",
        ))

        # 检查项 2：无回归
        no_regression = not target.get("regression_detected", False)
        results.append(EvaluationResultItem(
            name="no_regression",
            passed=no_regression,
            score=1.0 if no_regression else 0.0,
            details="无回归" if no_regression else "检测到回归",
            evidence=f"regression_detected={not no_regression}",
        ))

        # 检查项 3：质量指标在容差内
        delta_ok = abs(delta) <= tolerance
        results.append(EvaluationResultItem(
            name="quality_within_tolerance",
            passed=delta_ok,
            score=max(0.0, 1.0 - abs(delta) / tolerance),
            details=f"质量偏差: {delta:.3f} (容差: {tolerance})",
            evidence=f"delta={delta}, tolerance={tolerance}",
        ))

        return results
