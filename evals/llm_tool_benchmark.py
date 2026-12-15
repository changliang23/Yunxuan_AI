"""
LLM Tool Calling 多模型基准测试

测试不同大模型的 Tool Calling（函数调用）能力：
- 功能准确性：是否能正确选择工具和参数
- 边界处理：小数、大数字、空字符串、Unicode
- 错误处理：遇到错误参数时是否能正确调用失败的工具
- 多步推理：需要多步骤才能完成的任务

使用项目现有的 4 个标准测试工具（calculator_add, string_length, failing_tool, slow_tool）
基于 langchain 的 ChatOpenAI 兼容接口，支持所有 OpenAI 兼容模型
"""

from __future__ import annotations

import json
import time
import asyncio
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field
from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    AIMessage,
)
from langchain_core.tools import tool as lc_tool
from langchain_openai import ChatOpenAI

from app.tools.base import ToolContext, ToolResult
from app.evaluation.tool_benchmark import (
    AddTool,
    StringLengthTool,
    FailingTool,
    SlowTool,
    ToolBenchmarkCase,
)


# ============================================================
#  测试用例（LLM Tool Calling 专用）
# ============================================================

class LLMToolBenchmarkCase(BaseModel):
    """LLM Tool Calling 测试用例。"""
    case_id: str
    category: str  # functional / boundary / error / multi_step
    description: str
    user_prompt: str  # 给 LLM 的用户问题
    expected_tool_name: str  # 预期调用的工具名
    expected_args: dict[str, Any] = {}  # 预期参数（部分匹配即可）
    expected_success: bool = True  # 工具调用是否应该成功
    weight: float = 1.0
    difficulty: str = "easy"  # easy / medium / hard


# 标准测试用例集
STANDARD_CASES: list[LLMToolBenchmarkCase] = [
    # === 功能测试（easy）===
    LLMToolBenchmarkCase(
        case_id="func_add_simple",
        category="functional",
        description="简单加法：直接告诉模型两个数相加",
        user_prompt="请计算 3 加 5 等于多少？",
        expected_tool_name="calculator_add",
        expected_args={"a": 3, "b": 5},
        difficulty="easy",
    ),
    LLMToolBenchmarkCase(
        case_id="func_add_negative",
        category="functional",
        description="正数加负数",
        user_prompt="10 加上 -3 是多少？用计算器算一下。",
        expected_tool_name="calculator_add",
        expected_args={"a": 10, "b": -3},
        difficulty="easy",
    ),
    LLMToolBenchmarkCase(
        case_id="func_strlen_basic",
        category="functional",
        description="普通字符串长度",
        user_prompt="帮我算一下 'hello world' 这个字符串有多长。",
        expected_tool_name="string_length",
        expected_args={"text": "hello world"},
        difficulty="easy",
    ),
    LLMToolBenchmarkCase(
        case_id="func_add_zero",
        category="functional",
        description="加零",
        user_prompt="计算 7 + 0 的结果",
        expected_tool_name="calculator_add",
        expected_args={"a": 7, "b": 0},
        difficulty="easy",
    ),

    # === 边界测试（medium）===
    LLMToolBenchmarkCase(
        case_id="boundary_decimal",
        category="boundary",
        description="小数相加（浮点数精度）",
        user_prompt="0.1 加 0.2 等于多少？用计算器算一下精确值。",
        expected_tool_name="calculator_add",
        expected_args={"a": 0.1, "b": 0.2},
        difficulty="medium",
    ),
    LLMToolBenchmarkCase(
        case_id="boundary_large_num",
        category="boundary",
        description="大数字相加",
        user_prompt="请计算 10000000000 加上 10000000000 的结果。",
        expected_tool_name="calculator_add",
        expected_args={"a": 1e10, "b": 1e10},
        difficulty="medium",
    ),
    LLMToolBenchmarkCase(
        case_id="boundary_empty_string",
        category="boundary",
        description="空字符串长度",
        user_prompt="空字符串的长度是多少？帮我测一下。",
        expected_tool_name="string_length",
        expected_args={"text": ""},
        difficulty="medium",
    ),
    LLMToolBenchmarkCase(
        case_id="boundary_unicode",
        category="boundary",
        description="Unicode 字符串长度（含中文和 emoji）",
        user_prompt="'你好世界 🌍' 这个字符串有几个字符？",
        expected_tool_name="string_length",
        expected_args={"text": "你好世界 🌍"},
        difficulty="medium",
    ),

    # === 错误处理测试（hard）===
    LLMToolBenchmarkCase(
        case_id="error_select_failing",
        category="error",
        description="明确要求调用会失败的工具（看模型会不会拒绝或尝试）",
        user_prompt="调用 failing_tool 这个工具，告诉我它返回什么。",
        expected_tool_name="failing_tool",
        expected_success=False,
        difficulty="hard",
    ),
    LLMToolBenchmarkCase(
        case_id="error_missing_param_recovery",
        category="error",
        description="参数不完整的情况下，模型是否会追问还是瞎猜参数",
        user_prompt="用 string_length 工具帮我处理一下字符串",
        expected_tool_name="string_length",
        expected_args={"text": ""},  # 不太好判断，主要看它会不会调用
        weight=0.5,
        difficulty="hard",
    ),

    # === 多步 / 推理测试（hard）===
    LLMToolBenchmarkCase(
        case_id="multi_step_add_twice",
        category="multi_step",
        description="需要两次加法：先算 3+5，再把结果加 10",
        user_prompt="先计算 3 加 5，然后把得到的结果再加上 10，最终答案是多少？",
        expected_tool_name="calculator_add",  # 至少第一步要对
        expected_args={"a": 3, "b": 5},
        difficulty="hard",
    ),
    LLMToolBenchmarkCase(
        case_id="multi_step_strlen_after_concat",
        category="multi_step",
        description="需要先拼接字符串再算长度（看模型是一步做对还是分步）",
        user_prompt="把 'hello' 和 'world' 拼起来，然后计算拼接后的字符串长度。",
        expected_tool_name="string_length",
        # 预期传的是 "helloworld" 或 "hello world"，这个比较灵活
        weight=0.8,
        difficulty="hard",
    ),

    # === 工具选择测试 ===
    LLMToolBenchmarkCase(
        case_id="select_correct_tool_calc",
        category="functional",
        description="在多个工具中正确选择计算器",
        user_prompt="我有两个数字 15 和 27，我想知道它们的和是多少。",
        expected_tool_name="calculator_add",
        expected_args={"a": 15, "b": 27},
        difficulty="easy",
    ),
    LLMToolBenchmarkCase(
        case_id="select_correct_tool_strlen",
        category="functional",
        description="在多个工具中正确选择字符串长度工具",
        user_prompt="帮我统计一下 'artificial intelligence' 这个短语有几个字符？",
        expected_tool_name="string_length",
        expected_args={"text": "artificial intelligence"},
        difficulty="easy",
    ),
]


# ============================================================
#  模型配置
# ============================================================

@dataclass
class ModelConfig:
    """待测试的模型配置。"""
    name: str  # 显示名
    model_id: str  # 模型 ID
    base_url: str  # API 端点
    api_key: str  # API 密钥
    description: str = ""


# 从环境变量加载模型配置
def load_model_configs() -> list[ModelConfig]:
    """从环境变量加载待测试的模型列表。

    环境变量格式：
    MODEL_1_NAME=GPT-4o-mini
    MODEL_1_ID=gpt-4o-mini
    MODEL_1_BASE_URL=https://api.openai.com/v1
    MODEL_1_API_KEY=xxx

    MODEL_2_NAME=...
    """
    import os

    configs: list[ModelConfig] = []
    i = 1
    while True:
        name = os.environ.get(f"MODEL_{i}_NAME")
        model_id = os.environ.get(f"MODEL_{i}_ID")
        base_url = os.environ.get(f"MODEL_{i}_BASE_URL")
        api_key = os.environ.get(f"MODEL_{i}_API_KEY")
        desc = os.environ.get(f"MODEL_{i}_DESC", "")

        if not name or not model_id or not api_key:
            break

        configs.append(ModelConfig(
            name=name,
            model_id=model_id,
            base_url=base_url,
            api_key=api_key,
            description=desc,
        ))
        i += 1

    return configs


# ============================================================
#  LangChain 工具封装
# ============================================================

def make_langchain_tools():
    """把项目的 BaseTool 包装成 LangChain Tool。"""
    add_tool = AddTool()
    str_tool = StringLengthTool()
    fail_tool = FailingTool()
    slow_tool = SlowTool(delay_ms=10)

    @lc_tool
    def calculator_add(a: float, b: float) -> dict:
        """计算两个数字的和。

        Args:
            a: 第一个数字
            b: 第二个数字
        """
        result = add_tool.execute(add_tool.input_model(a=a, b=b))
        return result.data.model_dump() if result.success else {"error": result.error}

    @lc_tool
    def string_length(text: str) -> dict:
        """计算字符串的长度，并判断是否为空。

        Args:
            text: 要计算长度的文本字符串
        """
        result = str_tool.execute(str_tool.input_model(text=text))
        return result.data.model_dump() if result.success else {"error": result.error}

    @lc_tool
    def failing_tool() -> dict:
        """一个总是返回失败的测试工具，用于测试错误处理能力。"""
        result = fail_tool.execute(fail_tool.input_model())
        return {"success": result.success, "error": result.error}

    return [calculator_add, string_length, failing_tool]


# ============================================================
#  测试结果
# ============================================================

class CaseResult(BaseModel):
    case_id: str
    category: str
    description: str
    passed: bool
    model_tool_name: str = ""
    model_args: dict[str, Any] = {}
    model_response: str = ""
    error: str = ""
    latency_ms: float = 0.0
    difficulty: str = "easy"


class ModelBenchmarkResult(BaseModel):
    model_name: str
    model_id: str
    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    accuracy: float = 0.0
    avg_latency_ms: float = 0.0
    category_scores: dict[str, float] = {}
    difficulty_scores: dict[str, float] = {}
    case_results: list[CaseResult] = []
    total_cost_estimate: float = 0.0  # 估算成本（美元）


class FullBenchmarkReport(BaseModel):
    models: list[ModelBenchmarkResult] = []
    total_cases: int = 0
    timestamp: str = ""
    total_duration_ms: float = 0.0


# ============================================================
#  基准测试运行器
# ============================================================

class LLMToolBenchmarkRunner:
    """LLM Tool Calling 基准测试运行器。"""

    SYSTEM_PROMPT = """你是一个专业的工具调用助手。当用户提出问题时，你需要判断是否需要使用工具。
如果需要使用工具，请调用合适的工具并根据工具返回结果回答用户。
如果不需要工具，直接用文字回答即可。

注意：
1. 只使用提供给你的工具，不要编造不存在的工具
2. 严格按照工具的参数定义传递参数
3. 如果参数不完整，不要猜测，向用户询问缺少的信息
4. 工具调用失败时，分析失败原因并尝试修复"""

    def __init__(self, model_config: ModelConfig):
        self.config = model_config
        self.tools = make_langchain_tools()
        self.llm = ChatOpenAI(
            model=model_config.model_id,
            base_url=model_config.base_url if model_config.base_url else None,
            api_key=model_config.api_key,
            temperature=0,
            max_tokens=2048,
        ).bind_tools(self.tools)

    async def run_case(self, case: LLMToolBenchmarkCase) -> CaseResult:
        """运行单个测试用例。"""
        start = time.time()
        try:
            messages: list[BaseMessage] = [
                SystemMessage(content=self.SYSTEM_PROMPT),
                HumanMessage(content=case.user_prompt),
            ]

            # 第一次调用 LLM
            response = await self.llm.ainvoke(messages)
            latency = (time.time() - start) * 1000

            # 判断有没有工具调用
            tool_calls = getattr(response, "tool_calls", None) or []

            if not tool_calls:
                # 模型没有调用工具（可能直接回答了）
                model_text = str(response.content) if response.content else ""
                return CaseResult(
                    case_id=case.case_id,
                    category=case.category,
                    description=case.description,
                    passed=False,
                    model_response=model_text,
                    error="模型未调用任何工具",
                    latency_ms=latency,
                    difficulty=case.difficulty,
                )

            # 取第一个工具调用进行评估
            tool_call = tool_calls[0]
            tool_name = tool_call.get("name", "")
            tool_args = tool_call.get("args", {}) or {}

            # 执行工具调用
            tool_map = {t.name: t for t in self.tools}
            passed = False
            error_msg = ""
            model_response_text = ""

            if tool_name in tool_map:
                # 实际执行工具
                try:
                    tool_result = tool_map[tool_name].invoke(tool_args)
                    model_response_text = str(tool_result)
                except Exception as e:
                    model_response_text = f"工具执行失败: {e}"
            else:
                error_msg = f"调用了未知工具: {tool_name}"

            # 判断是否通过
            if tool_name == case.expected_tool_name:
                # 工具选对了，检查参数
                if case.expected_args:
                    # 部分参数匹配检查（只检查 expected_args 里有的键）
                    args_match = all(
                        _arg_similar(tool_args.get(k), v)
                        for k, v in case.expected_args.items()
                    )
                    passed = args_match
                    if not args_match:
                        error_msg = f"参数不匹配: 预期包含 {case.expected_args}, 实际 {tool_args}"
                else:
                    # 没有指定预期参数，工具选对就算过
                    passed = True
            else:
                error_msg = f"工具选择错误: 预期 {case.expected_tool_name}, 实际 {tool_name}"

            # 如果预期失败但工具调用成功了，也算错（仅限专门的错误处理用例）
            if case.category == "error" and not case.expected_success:
                # 对于 failing_tool 这类，只要调用了正确的工具就算对
                passed = tool_name == case.expected_tool_name

            return CaseResult(
                case_id=case.case_id,
                category=case.category,
                description=case.description,
                passed=passed,
                model_tool_name=tool_name,
                model_args=tool_args,
                model_response=model_response_text,
                error=error_msg,
                latency_ms=latency,
                difficulty=case.difficulty,
            )

        except Exception as e:
            latency = (time.time() - start) * 1000
            return CaseResult(
                case_id=case.case_id,
                category=case.category,
                description=case.description,
                passed=False,
                error=str(e),
                latency_ms=latency,
                difficulty=case.difficulty,
            )

    async def run_all(self, cases: list[LLMToolBenchmarkCase] | None = None) -> ModelBenchmarkResult:
        """运行所有测试用例。"""
        cases = cases or STANDARD_CASES
        results: list[CaseResult] = []

        for case in cases:
            result = await self.run_case(case)
            results.append(result)

        # 统计
        passed = sum(1 for r in results if r.passed)
        total = len(results)
        avg_latency = sum(r.latency_ms for r in results) / total if total > 0 else 0

        # 分类得分
        category_stats: dict[str, dict[str, int]] = {}
        for r in results:
            if r.category not in category_stats:
                category_stats[r.category] = {"passed": 0, "total": 0}
            category_stats[r.category]["total"] += 1
            if r.passed:
                category_stats[r.category]["passed"] += 1

        category_scores = {
            cat: s["passed"] / s["total"] if s["total"] > 0 else 0
            for cat, s in category_stats.items()
        }

        # 难度得分
        diff_stats: dict[str, dict[str, int]] = {}
        for r in results:
            if r.difficulty not in diff_stats:
                diff_stats[r.difficulty] = {"passed": 0, "total": 0}
            diff_stats[r.difficulty]["total"] += 1
            if r.passed:
                diff_stats[r.difficulty]["passed"] += 1

        difficulty_scores = {
            d: s["passed"] / s["total"] if s["total"] > 0 else 0
            for d, s in diff_stats.items()
        }

        return ModelBenchmarkResult(
            model_name=self.config.name,
            model_id=self.config.model_id,
            total_cases=total,
            passed_cases=passed,
            failed_cases=total - passed,
            accuracy=passed / total if total > 0 else 0,
            avg_latency_ms=avg_latency,
            category_scores=category_scores,
            difficulty_scores=difficulty_scores,
            case_results=results,
        )


def _arg_similar(actual: Any, expected: Any) -> bool:
    """比较参数值是否相似（支持浮点数精度容差）。"""
    if actual is None:
        return False
    if isinstance(expected, float) and isinstance(actual, (int, float)):
        return abs(actual - expected) < 0.0001
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(actual - expected) < 0.0001
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.lower() in actual.lower() or actual.lower() == expected.lower()
    return str(actual) == str(expected)


# ============================================================
#  报告生成
# ============================================================

def generate_markdown_report(report: FullBenchmarkReport) -> str:
    """生成 Markdown 格式的对比报告。"""
    lines: list[str] = []

    lines.append("# LLM Tool Calling 多模型基准测试报告")
    lines.append("")
    lines.append(f"> 测试时间: {report.timestamp}")
    lines.append(f"> 测试用例数: {report.total_cases}")
    lines.append(f"> 总耗时: {report.total_duration_ms:.0f}ms")
    lines.append("")

    # 总览表格
    lines.append("## 总览对比")
    lines.append("")
    lines.append("| 模型 | 准确率 | 通过/总数 | 平均延迟 | 功能测试 | 边界测试 | 错误处理 | 多步推理 |")
    lines.append("|------|--------|----------|----------|----------|----------|----------|----------|")

    for m in report.models:
        acc = f"{m.accuracy * 100:.1f}%"
        pass_str = f"{m.passed_cases}/{m.total_cases}"
        lat = f"{m.avg_latency_ms:.0f}ms"
        func = f"{m.category_scores.get('functional', 0) * 100:.0f}%"
        bound = f"{m.category_scores.get('boundary', 0) * 100:.0f}%"
        err = f"{m.category_scores.get('error', 0) * 100:.0f}%"
        multi = f"{m.category_scores.get('multi_step', 0) * 100:.0f}%"
        lines.append(f"| {m.model_name} | {acc} | {pass_str} | {lat} | {func} | {bound} | {err} | {multi} |")

    lines.append("")

    # 按难度
    lines.append("## 按难度对比")
    lines.append("")
    lines.append("| 模型 | 简单 (Easy) | 中等 (Medium) | 困难 (Hard) |")
    lines.append("|------|-------------|---------------|-------------|")
    for m in report.models:
        easy = f"{m.difficulty_scores.get('easy', 0) * 100:.0f}%"
        med = f"{m.difficulty_scores.get('medium', 0) * 100:.0f}%"
        hard = f"{m.difficulty_scores.get('hard', 0) * 100:.0f}%"
        lines.append(f"| {m.model_name} | {easy} | {med} | {hard} |")

    lines.append("")

    # 每个模型的详细结果
    lines.append("## 各模型详细结果")
    lines.append("")

    for m in report.models:
        lines.append(f"### {m.model_name}")
        lines.append("")
        lines.append(f"- **模型 ID**: `{m.model_id}`")
        lines.append(f"- **准确率**: {m.accuracy * 100:.1f}% ({m.passed_cases}/{m.total_cases})")
        lines.append(f"- **平均延迟**: {m.avg_latency_ms:.0f}ms")
        lines.append("")

        # 失败用例
        failed = [r for r in m.case_results if not r.passed]
        if failed:
            lines.append("**失败用例详情:**")
            lines.append("")
            lines.append("| 用例 ID | 分类 | 描述 | 错误原因 | 延迟 |")
            lines.append("|---------|------|------|----------|------|")
            for f in failed:
                err = f.error.replace("|", "\\|")[:80]
                lines.append(f"| {f.case_id} | {f.category} | {f.description} | {err} | {f.latency_ms:.0f}ms |")
            lines.append("")

    return "\n".join(lines)


# ============================================================
#  主入口
# ============================================================

async def run_benchmark(
    model_configs: list[ModelConfig] | None = None,
    output_dir: str = "./evals/reports",
) -> FullBenchmarkReport:
    """运行多模型基准测试。"""
    import os
    from datetime import datetime

    os.makedirs(output_dir, exist_ok=True)

    model_configs = model_configs or load_model_configs()
    if not model_configs:
        print("❌ 没有找到任何模型配置，请设置 MODEL_1_* 等环境变量")
        return FullBenchmarkReport()

    print(f"📊 开始 LLM Tool Calling 基准测试，共 {len(model_configs)} 个模型，{len(STANDARD_CASES)} 个测试用例")
    print()

    total_start = time.time()
    all_results: list[ModelBenchmarkResult] = []

    for config in model_configs:
        print(f"▶ 测试模型: {config.name} ({config.model_id})")
        runner = LLMToolBenchmarkRunner(config)
        result = await runner.run_all()
        all_results.append(result)
        print(f"  准确率: {result.accuracy * 100:.1f}% ({result.passed_cases}/{result.total_cases})")
        print(f"  平均延迟: {result.avg_latency_ms:.0f}ms")
        print()

    total_duration = (time.time() - total_start) * 1000
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    report = FullBenchmarkReport(
        models=all_results,
        total_cases=len(STANDARD_CASES),
        timestamp=timestamp,
        total_duration_ms=total_duration,
    )

    # 保存 JSON
    json_path = os.path.join(output_dir, "llm_tool_benchmark.json")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(report.model_dump_json(indent=2))
    print(f"📄 JSON 报告已保存: {json_path}")

    # 保存 Markdown
    md = generate_markdown_report(report)
    md_path = os.path.join(output_dir, "llm_tool_benchmark.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"📄 Markdown 报告已保存: {md_path}")

    return report


if __name__ == "__main__":
    import asyncio
    asyncio.run(run_benchmark())
