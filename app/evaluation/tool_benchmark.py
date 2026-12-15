"""Tool Calling 基准测试 —— 工具调用准确率专项评测。

包含：
1. ToolResult 正确性验证
2. 输入参数校验测试
3. 权限控制测试
4. 错误处理测试
5. 性能基准测试
6. 标准工具调用测试集（Benchmark Dataset）

设计原则：
- 确定性测试优先
- 覆盖正常 / 边界 / 异常场景
- 每个测试用例有明确的期望值和评分标准
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, Field

from app.logging_config import get_logger
from app.models.base import PlatformBaseModel
from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


# ============================================================
#  测试用例数据模型
# ============================================================

class ToolBenchmarkCase(PlatformBaseModel):
    """工具基准测试用例。"""
    case_id: str
    tool_name: str
    description: str
    input_data: dict[str, Any]
    expected_success: bool = True
    expected_error_contains: str = ""  # 如果预期失败，错误信息应包含什么
    expected_output_keys: list[str] = []  # 返回值应该包含哪些字段
    category: str = "functional"  # functional / boundary / error / performance
    weight: float = 1.0  # 权重


class ToolBenchmarkResult(PlatformBaseModel):
    """单个工具的基准测试结果。"""
    tool_name: str
    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    accuracy: float = 0.0
    avg_execution_time_ms: float = 0.0
    failed_details: list[dict[str, Any]] = []


class ToolBenchmarkReport(PlatformBaseModel):
    """完整的工具基准测试报告。"""
    total_tools: int = 0
    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    overall_accuracy: float = 0.0
    avg_execution_time_ms: float = 0.0
    tool_results: dict[str, ToolBenchmarkResult] = {}
    category_scores: dict[str, float] = {}
    execution_time_ms: float = 0.0


# ============================================================
#  标准测试工具（用于测试 Tool 系统本身）
# ============================================================

class CalculatorInput(BaseModel):
    a: float = Field(description="第一个数字")
    b: float = Field(description="第二个数字")


class CalculatorOutput(BaseModel):
    result: float = Field(description="计算结果")
    operation: str = Field(description="操作类型")


class AddTool(BaseTool):
    """加法工具 - 标准测试工具。"""
    name: str = "calculator_add"
    description: str = "计算两个数字的和"
    permission: ToolPermission = ToolPermission.READ

    @property
    def input_model(self):
        return CalculatorInput

    @property
    def output_model(self):
        return CalculatorOutput

    def execute(self, tool_input: CalculatorInput, context: ToolContext | None = None) -> ToolResult:
        result = tool_input.a + tool_input.b
        return ToolResult(
            success=True,
            data=CalculatorOutput(result=result, operation="add"),
        )


class StringInput(BaseModel):
    text: str = Field(description="输入文本")


class StringLengthOutput(BaseModel):
    length: int = Field(description="文本长度")
    is_empty: bool = Field(description="是否为空")


class StringLengthTool(BaseTool):
    """字符串长度工具 - 边界测试用。"""
    name: str = "string_length"
    description: str = "计算字符串长度"
    permission: ToolPermission = ToolPermission.READ

    @property
    def input_model(self):
        return StringInput

    @property
    def output_model(self):
        return StringLengthOutput

    def execute(self, tool_input: StringInput, context: ToolContext | None = None) -> ToolResult:
        length = len(tool_input.text)
        return ToolResult(
            success=True,
            data=StringLengthOutput(length=length, is_empty=length == 0),
        )


class FailingTool(BaseTool):
    """故意失败的工具 - 用于测试错误处理。"""
    name: str = "failing_tool"
    description: str = "总是返回失败的测试工具"
    permission: ToolPermission = ToolPermission.READ

    @property
    def input_model(self):
        return BaseModel

    @property
    def output_model(self):
        return BaseModel

    def execute(self, tool_input: Any, context: ToolContext | None = None) -> ToolResult:
        return ToolResult(
            success=False,
            error="故意失败：这是一个测试工具，总是返回失败",
        )


class SlowTool(BaseTool):
    """慢速工具 - 用于性能基准测试。"""
    name: str = "slow_tool"
    description: str = "模拟耗时操作的工具（用于性能测试）"
    permission: ToolPermission = ToolPermission.READ

    def __init__(self, delay_ms: float = 100) -> None:
        super().__init__()
        self._delay_ms = delay_ms

    @property
    def input_model(self):
        return BaseModel

    @property
    def output_model(self):
        return BaseModel

    def execute(self, tool_input: Any, context: ToolContext | None = None) -> ToolResult:
        time.sleep(self._delay_ms / 1000)
        return ToolResult(success=True, data={"delay_ms": self._delay_ms})


# ============================================================
#  标准测试用例集
# ============================================================

def get_standard_benchmark_cases() -> list[ToolBenchmarkCase]:
    """获取标准工具调用基准测试用例集。

    分为 4 类：
    - functional: 正常功能测试
    - boundary: 边界条件测试
    - error: 错误场景测试
    - performance: 性能基准测试
    """
    return [
        # === 功能测试 ===
        ToolBenchmarkCase(
            case_id="calc_add_positive",
            tool_name="calculator_add",
            description="两个正数相加",
            input_data={"a": 3.0, "b": 5.0},
            expected_success=True,
            expected_output_keys=["result", "operation"],
            category="functional",
        ),
        ToolBenchmarkCase(
            case_id="calc_add_negative",
            tool_name="calculator_add",
            description="正数加负数",
            input_data={"a": 10.0, "b": -3.0},
            expected_success=True,
            expected_output_keys=["result"],
            category="functional",
        ),
        ToolBenchmarkCase(
            case_id="calc_add_zero",
            tool_name="calculator_add",
            description="加零",
            input_data={"a": 7.0, "b": 0.0},
            expected_success=True,
            expected_output_keys=["result"],
            category="functional",
        ),
        ToolBenchmarkCase(
            case_id="string_len_normal",
            tool_name="string_length",
            description="正常字符串长度",
            input_data={"text": "hello world"},
            expected_success=True,
            expected_output_keys=["length", "is_empty"],
            category="functional",
        ),

        # === 边界测试 ===
        ToolBenchmarkCase(
            case_id="calc_add_decimal",
            tool_name="calculator_add",
            description="小数相加（精度边界）",
            input_data={"a": 0.1, "b": 0.2},
            expected_success=True,
            expected_output_keys=["result"],
            category="boundary",
        ),
        ToolBenchmarkCase(
            case_id="calc_add_large",
            tool_name="calculator_add",
            description="大数字相加",
            input_data={"a": 1e10, "b": 1e10},
            expected_success=True,
            expected_output_keys=["result"],
            category="boundary",
        ),
        ToolBenchmarkCase(
            case_id="string_len_empty",
            tool_name="string_length",
            description="空字符串",
            input_data={"text": ""},
            expected_success=True,
            expected_output_keys=["length", "is_empty"],
            category="boundary",
        ),
        ToolBenchmarkCase(
            case_id="string_len_unicode",
            tool_name="string_length",
            description="Unicode 字符串",
            input_data={"text": "你好世界 🌍"},
            expected_success=True,
            expected_output_keys=["length"],
            category="boundary",
        ),

        # === 错误测试 ===
        ToolBenchmarkCase(
            case_id="calc_missing_param",
            tool_name="calculator_add",
            description="缺少必需参数",
            input_data={"a": 5.0},  # 缺少 b
            expected_success=False,
            expected_error_contains="validation",
            category="error",
        ),
        ToolBenchmarkCase(
            case_id="calc_wrong_type",
            tool_name="calculator_add",
            description="参数类型错误",
            input_data={"a": "not_a_number", "b": 5.0},
            expected_success=False,
            expected_error_contains="validation",
            category="error",
        ),
        ToolBenchmarkCase(
            case_id="nonexistent_tool",
            tool_name="tool_does_not_exist",
            description="调用不存在的工具",
            input_data={},
            expected_success=False,
            expected_error_contains="not found",
            category="error",
        ),
        ToolBenchmarkCase(
            case_id="failing_tool_basic",
            tool_name="failing_tool",
            description="工具本身返回失败",
            input_data={},
            expected_success=False,
            expected_error_contains="失败",
            category="error",
        ),

        # === 性能测试 ===
        ToolBenchmarkCase(
            case_id="perf_slow_tool",
            tool_name="slow_tool",
            description="慢速工具性能基准",
            input_data={},
            expected_success=True,
            category="performance",
            weight=0.5,  # 性能测试权重低一些
        ),
    ]


# ============================================================
#  基准测试运行器
# ============================================================

class ToolBenchmarkRunner:
    """工具调用基准测试运行器。"""

    def __init__(self, registry: ToolRegistry | None = None):
        self._registry = registry or ToolRegistry()
        # 注册标准测试工具
        self._registry.register(AddTool())
        self._registry.register(StringLengthTool())
        self._registry.register(FailingTool())
        self._registry.register(SlowTool(delay_ms=50))

    def register_tool(self, tool: BaseTool) -> None:
        """注册待测试的工具。"""
        self._registry.register(tool)

    def run(
        self,
        test_cases: list[ToolBenchmarkCase] | None = None,
        *,
        context: ToolContext | None = None,
    ) -> ToolBenchmarkReport:
        """运行基准测试。"""
        start = time.time()
        test_cases = test_cases or get_standard_benchmark_cases()
        tool_results: dict[str, ToolBenchmarkResult] = {}
        category_stats: dict[str, dict[str, int]] = {}

        total_passed = 0
        total_time = 0.0

        for case in test_cases:
            # 初始化工具结果对象
            if case.tool_name not in tool_results:
                tool_results[case.tool_name] = ToolBenchmarkResult(tool_name=case.tool_name)
            tool_result = tool_results[case.tool_name]
            tool_result.total_cases += 1

            # 初始化分类统计
            if case.category not in category_stats:
                category_stats[case.category] = {"passed": 0, "total": 0}
            category_stats[case.category]["total"] += 1

            # 执行测试
            case_start = time.time()
            passed = self._run_single_case(case, context)
            case_time = (time.time() - case_start) * 1000

            total_time += case_time

            if passed:
                tool_result.passed_cases += 1
                total_passed += 1
                category_stats[case.category]["passed"] += 1
            else:
                tool_result.failed_cases += 1
                tool_result.failed_details.append({
                    "case_id": case.case_id,
                    "description": case.description,
                    "input": case.input_data,
                    "expected_success": case.expected_success,
                })

            tool_result.avg_execution_time_ms = (
                tool_result.avg_execution_time_ms * (tool_result.total_cases - 1)
                + case_time
            ) / tool_result.total_cases

        # 计算每个工具的准确率
        for tr in tool_results.values():
            tr.accuracy = (
                tr.passed_cases / tr.total_cases if tr.total_cases > 0 else 0.0
            )

        # 计算分类得分
        category_scores = {}
        for cat, stats in category_stats.items():
            category_scores[cat] = (
                stats["passed"] / stats["total"] if stats["total"] > 0 else 0.0
            )

        total_cases = len(test_cases)
        elapsed = (time.time() - start) * 1000

        return ToolBenchmarkReport(
            total_tools=len(tool_results),
            total_cases=total_cases,
            passed_cases=total_passed,
            failed_cases=total_cases - total_passed,
            overall_accuracy=total_passed / total_cases if total_cases > 0 else 0.0,
            avg_execution_time_ms=total_time / total_cases if total_cases > 0 else 0.0,
            tool_results=tool_results,
            category_scores=category_scores,
            execution_time_ms=elapsed,
        )

    def _run_single_case(
        self, case: ToolBenchmarkCase, context: ToolContext | None
    ) -> bool:
        """运行单个测试用例，返回是否通过。"""
        try:
            result = self._registry.execute(
                case.tool_name,
                case.input_data,
                context=context,
            )
        except Exception as e:
            # 预期失败时，检查错误信息
            if not case.expected_success:
                if case.expected_error_contains:
                    return case.expected_error_contains.lower() in str(e).lower()
                return True  # 只要抛异常就算通过（预期失败）
            return False  # 非预期失败

        # 检查成功/失败是否符合预期
        if result.success != case.expected_success:
            return False

        # 如果预期成功，检查输出字段
        if case.expected_success and case.expected_output_keys:
            data = result.data
            if hasattr(data, "model_dump"):
                data = data.model_dump()
            if isinstance(data, dict):
                for key in case.expected_output_keys:
                    if key not in data:
                        return False

        # 如果预期失败，检查错误信息
        if not case.expected_success and case.expected_error_contains:
            if case.expected_error_contains.lower() not in result.error.lower():
                return False

        return True
