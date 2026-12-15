"""Evaluation Engine —— 评估引擎。

编排多个评估器，生成综合评估报告。
所有结论必须可追溯（有 evidence 字段）。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.logging_config import get_logger
from app.models.base import PlatformBaseModel

from .evaluators import (
    BaseEvaluator,
    FunctionalEvaluator,
    GoldenEvaluator,
    QualityEvaluator,
    SecurityEvaluator,
    EvaluationResultItem,
)

logger = get_logger(__name__)


class EvaluationReport(PlatformBaseModel):
    """评估报告。"""
    report_id: str = ""
    name: str = ""
    overall_score: float = 0.0
    passed: bool = False
    total_items: int = 0
    passed_items: int = 0
    failed_items: int = 0
    categories: dict[str, list[EvaluationResultItem]] = {}
    category_scores: dict[str, float] = {}
    execution_time_ms: float = 0.0
    evidence_summary: dict[str, Any] = {}


class EvaluationEngine:
    """评估引擎。

    编排多个评估器，生成综合报告。
    """

    def __init__(
        self,
        evaluators: list[BaseEvaluator] | None = None,
        *,
        pass_threshold: float = 0.7,
        reports_dir: str = "./reports",
    ) -> None:
        self._evaluators = evaluators or [
            FunctionalEvaluator(),
            QualityEvaluator(),
            SecurityEvaluator(),
            GoldenEvaluator(),
        ]
        self.pass_threshold = pass_threshold
        self._reports_dir = Path(reports_dir)
        self._reports_dir.mkdir(parents=True, exist_ok=True)

    def add_evaluator(self, evaluator: BaseEvaluator) -> None:
        """添加评估器。"""
        self._evaluators.append(evaluator)

    def evaluate(
        self,
        target: dict[str, Any],
        *,
        name: str = "evaluation",
    ) -> EvaluationReport:
        """执行完整评估。

        Args:
            target: 待评估目标（通常是状态字典）
            name: 评估名称

        Returns:
            EvaluationReport
        """
        import uuid
        start = time.time()
        report_id = str(uuid.uuid4())

        logger.info(f"开始评估: {name} (id={report_id})")

        categories: dict[str, list[EvaluationResultItem]] = {}
        category_scores: dict[str, float] = {}
        all_items: list[EvaluationResultItem] = []

        # 运行每个评估器
        for evaluator in self._evaluators:
            try:
                items = evaluator.evaluate(target)
                categories[evaluator.name] = items
                all_items.extend(items)

                # 计算该类别的平均分
                if items:
                    avg_score = sum(i.score for i in items) / len(items)
                    category_scores[evaluator.name] = round(avg_score, 3)
                else:
                    category_scores[evaluator.name] = 0.0

                logger.info(
                    f"  {evaluator.name}: "
                    f"{sum(1 for i in items if i.passed)}/{len(items)} passed, "
                    f"score={category_scores[evaluator.name]}"
                )
            except Exception as e:
                logger.error(f"评估器 {evaluator.name} 执行失败: {e}")
                categories[evaluator.name] = []
                category_scores[evaluator.name] = 0.0

        # 综合分数
        total_items = len(all_items)
        passed_items = sum(1 for i in all_items if i.passed)
        failed_items = total_items - passed_items
        overall = sum(i.score for i in all_items) / total_items if total_items > 0 else 0.0
        overall = round(overall, 3)

        elapsed = round((time.time() - start) * 1000, 2)

        # 证据汇总（用于可追溯性）
        evidence_summary = {}
        for cat_name, items in categories.items():
            evidence_summary[cat_name] = [
                {"name": item.name, "evidence": item.evidence}
                for item in items
            ]

        report = EvaluationReport(
            report_id=report_id,
            name=name,
            overall_score=overall,
            passed=overall >= self.pass_threshold,
            total_items=total_items,
            passed_items=passed_items,
            failed_items=failed_items,
            categories=categories,
            category_scores=category_scores,
            execution_time_ms=elapsed,
            evidence_summary=evidence_summary,
        )

        logger.info(
            f"评估完成: {name}, score={overall}, "
            f"passed={report.passed}, time={elapsed}ms"
        )

        return report

    # ---- 报告持久化 ----

    def save_report(self, report: EvaluationReport, output_dir: str | None = None) -> Path:
        """保存评估报告为 JSON。"""
        out_dir = Path(output_dir) if output_dir else self._reports_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{report.name}_{report.report_id[:8]}.json"

        # 转换为可序列化的 dict
        data = report.model_dump()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"评估报告已保存: {path}")
        return path

    def generate_html_report(self, report: EvaluationReport, output_dir: str | None = None) -> Path:
        """生成 HTML 评估报告。"""
        out_dir = Path(output_dir) if output_dir else self._reports_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{report.name}_{report.report_id[:8]}.html"

        # 构建 HTML
        html = self._build_html(report)
        path.write_text(html, encoding="utf-8")
        logger.info(f"HTML 报告已生成: {path}")
        return path

    @staticmethod
    def _build_html(report: EvaluationReport) -> str:
        """构建 HTML 报告。"""
        # 状态颜色
        status_color = "#22c55e" if report.passed else "#ef4444"
        status_text = "通过" if report.passed else "未通过"

        # 各类别进度条
        category_sections = ""
        for cat_name, items in report.categories.items():
            score = report.category_scores.get(cat_name, 0.0)
            bar_color = "#22c55e" if score >= 0.8 else "#eab308" if score >= 0.6 else "#ef4444"

            items_html = ""
            for item in items:
                item_color = "#22c55e" if item.passed else "#ef4444"
                item_icon = "✓" if item.passed else "✗"
                items_html += f"""
                <div class="eval-item">
                    <div class="item-header">
                        <span class="item-status" style="color: {item_color}">{item_icon}</span>
                        <span class="item-name">{item.name}</span>
                        <span class="item-score">{item.score:.2f}</span>
                    </div>
                    <div class="item-details">{item.details}</div>
                    <div class="item-evidence">证据: {item.evidence}</div>
                </div>"""

            category_sections += f"""
            <div class="category-card">
                <h3>{cat_name}</h3>
                <div class="score-bar">
                    <div class="score-bar-fill" style="width: {score*100:.1f}%; background: {bar_color}"></div>
                    <span class="score-bar-text">{score:.3f}</span>
                </div>
                {items_html}
            </div>"""

        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>评估报告 - {report.name}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; margin: 0; padding: 20px; background: #f8fafc; color: #1e293b; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        .header {{ background: #fff; padding: 30px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 24px; }}
        .header h1 {{ margin: 0 0 16px 0; font-size: 28px; }}
        .overall-score {{ font-size: 48px; font-weight: bold; color: {status_color}; }}
        .status-badge {{ display: inline-block; padding: 6px 16px; border-radius: 20px; background: {status_color}; color: white; font-weight: 600; }}
        .stats {{ display: flex; gap: 24px; margin-top: 20px; }}
        .stat-item {{ text-align: center; }}
        .stat-value {{ font-size: 24px; font-weight: bold; }}
        .stat-label {{ color: #64748b; font-size: 14px; }}
        .category-card {{ background: #fff; padding: 24px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 20px; }}
        .category-card h3 {{ margin: 0 0 12px 0; font-size: 18px; }}
        .score-bar {{ position: relative; height: 24px; background: #e2e8f0; border-radius: 12px; margin-bottom: 16px; overflow: hidden; }}
        .score-bar-fill {{ height: 100%; border-radius: 12px; transition: width 0.3s; }}
        .score-bar-text {{ position: absolute; right: 10px; top: 50%; transform: translateY(-50%); font-size: 12px; font-weight: 600; }}
        .eval-item {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; margin-bottom: 8px; }}
        .item-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }}
        .item-status {{ font-weight: bold; font-size: 18px; }}
        .item-name {{ flex: 1; font-weight: 600; }}
        .item-score {{ font-family: monospace; }}
        .item-details {{ color: #475569; font-size: 14px; margin-left: 28px; }}
        .item-evidence {{ color: #64748b; font-size: 12px; margin-left: 28px; margin-top: 4px; font-family: monospace; }}
        .footer {{ text-align: center; color: #94a3b8; font-size: 12px; margin-top: 24px; }}
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>评估报告 — {report.name}</h1>
        <div class="overall-score">{report.overall_score:.3f}</div>
        <span class="status-badge">{status_text}</span>
        <div class="stats">
            <div class="stat-item">
                <div class="stat-value">{report.total_items}</div>
                <div class="stat-label">总检查项</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #22c55e">{report.passed_items}</div>
                <div class="stat-label">通过</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #ef4444">{report.failed_items}</div>
                <div class="stat-label">失败</div>
            </div>
            <div class="stat-item">
                <div class="stat-value">{report.execution_time_ms:.0f}ms</div>
                <div class="stat-label">耗时</div>
            </div>
        </div>
    </div>

    {category_sections}

    <div class="footer">
        报告 ID: {report.report_id} | 生成于: {report.execution_time_ms}ms
    </div>
</div>
</body>
</html>"""


# 为兼容 EvaluationResult 别名
EvaluationResult = EvaluationReport
