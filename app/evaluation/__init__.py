"""Evaluation Platform —— 评估平台。

确定性评估优先，LLM-as-Judge 仅用于语义质量，
绝不用于安全决策。
"""

from .engine import EvaluationEngine, EvaluationResult
from .evaluators import (
    BaseEvaluator,
    FunctionalEvaluator,
    QualityEvaluator,
    SecurityEvaluator,
    GoldenEvaluator,
)
from .tool_benchmark import (
    ToolBenchmarkCase,
    ToolBenchmarkResult,
    ToolBenchmarkReport,
    ToolBenchmarkRunner,
    get_standard_benchmark_cases,
)
from .hierarchical import (
    EvaluationLevel,
    HierarchicalEvaluationConfig,
    HierarchicalEvaluationReport,
    HierarchicalEvaluationRunner,
)

__all__ = [
    "EvaluationEngine",
    "EvaluationResult",
    "BaseEvaluator",
    "FunctionalEvaluator",
    "QualityEvaluator",
    "SecurityEvaluator",
    "GoldenEvaluator",
    "ToolBenchmarkCase",
    "ToolBenchmarkResult",
    "ToolBenchmarkReport",
    "ToolBenchmarkRunner",
    "get_standard_benchmark_cases",
    "EvaluationLevel",
    "HierarchicalEvaluationConfig",
    "HierarchicalEvaluationReport",
    "HierarchicalEvaluationRunner",
]
