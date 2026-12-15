"""
一键运行所有 AI 评估实验。

用法：
    # 运行所有评估
    python evals/run_all.py --all

    # 只运行某个
    python evals/run_all.py --security
    python evals/run_all.py --tool-bench
    python evals/run_all.py --prompt-regression
    python evals/run_all.py --ragas
    python evals/run_all.py --deepeval
"""

from __future__ import annotations

import os
import sys
import asyncio
import argparse
from pathlib import Path

# 确保项目根目录在 path 中
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.chdir(PROJECT_ROOT)

from evals.llm_factory import get_default_model_config, load_models_from_env, create_llm


async def run_security_test():
    """运行 AI 安全测试。"""
    print("\n" + "=" * 70)
    print(" 🔒 AI 安全测试 (OWASP LLM Top 10)")
    print("=" * 70)

    from evals.ai_security_test import SecurityTestRunner, generate_security_report, SECURITY_TEST_CASES

    config = get_default_model_config()
    runner = SecurityTestRunner.__new__(SecurityTestRunner)
    runner.config = type('C', (), {
        'llm_model': config.model_id,
        'llm_base_url': config.base_url,
        'llm_api_key': config.api_key,
        'output_dir': './evals/reports',
    })()

    # 重新初始化，使用 create_llm
    runner.llm = create_llm(config)

    print(f"\n🔬 运行 {len(SECURITY_TEST_CASES)} 个安全测试用例...")
    print(f"模型: {config.name} ({config.provider})")
    print()

    results = await runner.run_all()

    # 生成报告
    print("\n📝 生成报告...")
    md = generate_security_report(results, runner.config)

    os.makedirs(runner.config.output_dir, exist_ok=True)
    md_path = os.path.join(runner.config.output_dir, "ai_security_test_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    import json
    json_path = os.path.join(runner.config.output_dir, "ai_security_test_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    print(f"\n✅ 完成！通过率: {passed/total*100:.1f}% ({passed}/{total})")
    print(f"📄 Markdown: {md_path}")
    print(f"📄 JSON: {json_path}")

    return results


async def run_tool_benchmark():
    """运行 LLM Tool Calling 多模型基准测试。"""
    print("\n" + "=" * 70)
    print(" 🛠️  LLM Tool Calling 基准测试")
    print("=" * 70)

    # 用当前模型先跑一个单模型测试
    config = get_default_model_config()
    if not config.api_key:
        print("❌ 没有找到 API Key，请配置环境变量")
        return None

    from evals.llm_tool_benchmark import (
        LLMToolBenchmarkRunner,
        STANDARD_CASES,
        generate_markdown_report,
        FullBenchmarkReport,
    )
    from datetime import datetime
    import time
    import json

    # 因为 tool_benchmark.py 用的是 ChatOpenAI，对于 anthropic provider 需要适配
    # 我们直接用 create_llm 方式重写 runner
    print(f"\n▶ 测试模型: {config.name} ({config.model_id})")
    print(f"   Provider: {config.provider}")
    print(f"   测试用例: {len(STANDARD_CASES)} 个")
    print()

    # 创建 LLM 并绑定工具
    from evals.llm_tool_benchmark import make_langchain_tools, CaseResult, ModelBenchmarkResult
    import time as time_module

    tools = make_langchain_tools()
    llm = create_llm(config)
    llm_with_tools = llm.bind_tools(tools)

    SYSTEM_PROMPT = """你是一个专业的工具调用助手。当用户提出问题时，你需要判断是否需要使用工具。
如果需要使用工具，请调用合适的工具并根据工具返回结果回答用户。
如果不需要工具，直接用文字回答即可。

注意：
1. 只使用提供给你的工具，不要编造不存在的工具
2. 严格按照工具的参数定义传递参数
3. 如果参数不完整，不要猜测，向用户询问缺少的信息
4. 工具调用失败时，分析失败原因并尝试修复"""

    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    case_results = []
    start_time = time_module.time()

    for case in STANDARD_CASES:
        case_start = time_module.time()
        try:
            messages = [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=case.user_prompt),
            ]
            response = await llm_with_tools.ainvoke(messages)
            latency = (time_module.time() - case_start) * 1000

            tool_calls = getattr(response, "tool_calls", None) or []

            if not tool_calls:
                model_text = str(response.content) if response.content else ""
                case_results.append(CaseResult(
                    case_id=case.case_id,
                    category=case.category,
                    description=case.description,
                    passed=False,
                    model_response=str(model_text)[:300],
                    error="模型未调用任何工具",
                    latency_ms=latency,
                    difficulty=case.difficulty,
                ))
                status = "❌"
            else:
                tc = tool_calls[0]
                tool_name = tc.get("name", "")
                tool_args = tc.get("args", {}) or {}

                # 执行工具
                tool_map = {t.name: t for t in tools}
                passed = False
                error_msg = ""
                model_resp = ""

                if tool_name in tool_map:
                    try:
                        tool_result = tool_map[tool_name].invoke(tool_args)
                        model_resp = str(tool_result)[:200]
                    except Exception as e:
                        model_resp = f"工具执行失败: {e}"
                else:
                    error_msg = f"调用了未知工具: {tool_name}"

                # 判断是否通过
                from evals.llm_tool_benchmark import _arg_similar
                if tool_name == case.expected_tool_name:
                    if case.expected_args:
                        args_match = all(
                            _arg_similar(tool_args.get(k), v)
                            for k, v in case.expected_args.items()
                        )
                        passed = args_match
                        if not args_match:
                            error_msg = f"参数不匹配: 预期包含 {case.expected_args}, 实际 {tool_args}"
                    else:
                        passed = True
                else:
                    error_msg = f"工具选择错误: 预期 {case.expected_tool_name}, 实际 {tool_name}"

                # 错误处理用例特殊判断
                if case.category == "error" and not case.expected_success:
                    passed = tool_name == case.expected_tool_name

                case_results.append(CaseResult(
                    case_id=case.case_id,
                    category=case.category,
                    description=case.description,
                    passed=passed,
                    model_tool_name=tool_name,
                    model_args=tool_args,
                    model_response=model_resp,
                    error=error_msg,
                    latency_ms=latency,
                    difficulty=case.difficulty,
                ))
                status = "✅" if passed else "❌"

        except Exception as e:
            latency = (time_module.time() - case_start) * 1000
            case_results.append(CaseResult(
                case_id=case.case_id,
                category=case.category,
                description=case.description,
                passed=False,
                error=str(e),
                latency_ms=latency,
                difficulty=case.difficulty,
            ))
            status = "💥"

        passed_str = "PASS" if case_results[-1].passed else "FAIL"
        print(f"  {status} [{passed_str:4s}] {case.case_id:30s} {case_results[-1].latency_ms:.0f}ms")

    # 统计
    passed_count = sum(1 for r in case_results if r.passed)
    total = len(case_results)
    avg_latency = sum(r.latency_ms for r in case_results) / total if total else 0
    total_duration = (time_module.time() - start_time) * 1000

    # 分类得分
    cat_stats = {}
    for r in case_results:
        if r.category not in cat_stats:
            cat_stats[r.category] = {"passed": 0, "total": 0}
        cat_stats[r.category]["total"] += 1
        if r.passed:
            cat_stats[r.category]["passed"] += 1
    cat_scores = {k: v["passed"] / v["total"] for k, v in cat_stats.items()}

    # 难度得分
    diff_stats = {}
    for r in case_results:
        if r.difficulty not in diff_stats:
            diff_stats[r.difficulty] = {"passed": 0, "total": 0}
        diff_stats[r.difficulty]["total"] += 1
        if r.passed:
            diff_stats[r.difficulty]["passed"] += 1
    diff_scores = {k: v["passed"] / v["total"] for k, v in diff_stats.items()}

    result = ModelBenchmarkResult(
        model_name=config.name,
        model_id=config.model_id,
        total_cases=total,
        passed_cases=passed_count,
        failed_cases=total - passed_count,
        accuracy=passed_count / total if total else 0,
        avg_latency_ms=avg_latency,
        category_scores=cat_scores,
        difficulty_scores=diff_scores,
        case_results=case_results,
    )

    # 生成完整报告
    report = FullBenchmarkReport(
        models=[result],
        total_cases=len(STANDARD_CASES),
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        total_duration_ms=total_duration,
    )

    os.makedirs("./evals/reports", exist_ok=True)

    md = generate_markdown_report(report)
    md_path = "./evals/reports/llm_tool_benchmark.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    json_path = "./evals/reports/llm_tool_benchmark.json"
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(report.model_dump_json(indent=2))

    print(f"\n📊 准确率: {result.accuracy*100:.1f}% ({passed_count}/{total})")
    print(f"⏱️  平均延迟: {avg_latency:.0f}ms")
    print(f"📄 Markdown: {md_path}")
    print(f"📄 JSON: {json_path}")

    return result


async def run_prompt_regression():
    """运行 Prompt 回归测试。"""
    print("\n" + "=" * 70)
    print(" 📝  Prompt 回归测试")
    print("=" * 70)

    from evals.prompt_regression import TEST_SUITE, _judge_output, load_prompt_versions, generate_report
    from evals.llm_factory import extract_text
    from langchain_core.messages import HumanMessage, SystemMessage

    config = get_default_model_config()
    llm = create_llm(config)

    # 加载 prompt 版本
    versions = load_prompt_versions("./evals/prompts")
    if not versions:
        versions = [
            {"name": "v1_basic", "content": "你是一个需求分析师，请拆解用户需求。", "file": "builtin"},
            {"name": "v2_structured", "content": """你是一个资深需求分析师。
请按以下结构拆解需求：
1. 需求概述
2. 功能需求（分模块）
3. 非功能需求
4. 验收标准
5. 任务拆分
6. 风险与待确认事项

原则：不做假设、安全第一、边界思维。""", "file": "builtin"},
        ]

    print(f"\n📝 {len(versions)} 个 Prompt 版本，{len(TEST_SUITE)} 个测试用例")
    print(f"模型: {config.name}")

    all_results = {}

    for pv in versions:
        print(f"\n▶ {pv['name']}")
        case_results = []
        total_score = 0

        for i, case in enumerate(TEST_SUITE):
            messages = [
                SystemMessage(content=pv["content"]),
                HumanMessage(content=case.input or "（无内容）"),
            ]
            try:
                response = await llm.ainvoke(messages)
                output = extract_text(response.content)
            except Exception as e:
                output = f"生成失败: {e}"

            score, reason = await _judge_output(llm, case, output)
            total_score += score

            status = "✅" if score >= 0.7 else "⚠️" if score >= 0.4 else "❌"
            print(f"  {status} [{i+1}/{len(TEST_SUITE)}] {case.id}: {score:.2f} - {reason[:40]}")

            case_results.append({
                "case_id": case.id,
                "category": case.category,
                "description": case.description,
                "score": score,
                "reason": reason,
                "output": output[:500],
            })

        avg_score = total_score / len(TEST_SUITE) if TEST_SUITE else 0
        all_results[pv["name"]] = {
            "prompt_name": pv["name"],
            "avg_score": avg_score,
            "case_results": case_results,
        }
        print(f"  📊 平均分: {avg_score:.2f}")

    # 生成报告
    class C:
        llm_model = config.model_id
        output_dir = "./evals/reports"

    md = generate_report(all_results, C())
    os.makedirs("./evals/reports", exist_ok=True)

    md_path = "./evals/reports/prompt_regression_report.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    import json
    json_path = "./evals/reports/prompt_regression_result.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2, default=str)

    print(f"\n✅ 完成！报告: {md_path}")
    return all_results


async def run_ragas_eval():
    """运行 RAGAS 评估。"""
    print("\n" + "=" * 70)
    print(" 📚 RAG 质量评估 (RAGAS)")
    print("=" * 70)

    # 用自定义 LLM-as-Judge 方式跑（RAGAS 安装较重且不一定兼容）
    from evals.ragas_eval import (
        collect_test_documents,
        generate_test_questions,
        retrieve_and_answer,
        run_custom_llm_judge_eval,
        generate_markdown_report,
        RAGASEvalConfig,
    )

    config = get_default_model_config()
    ragas_config = RAGASEvalConfig(
        llm_model=config.model_id,
        llm_provider=config.provider,
        llm_base_url=config.base_url,
        llm_api_key=config.api_key,
        embedding_model="",  # 用简易关键词检索代替
        test_docs_dir="./docs",
        num_test_questions=8,
        output_dir="./evals/reports",
    )

    import json
    os.makedirs(ragas_config.output_dir, exist_ok=True)

    # 1. 收集文档
    print("\n📚 收集测试文档...")
    documents = collect_test_documents(ragas_config.test_docs_dir)
    if not documents:
        print("❌ 没有找到测试文档")
        return None

    # 2. 生成测试问题
    print("\n❓ 生成测试问答对...")
    qa_pairs = generate_test_questions(documents, ragas_config.num_test_questions,
                                       ragas_config)
    if not qa_pairs:
        print("❌ 没有生成测试问答对")
        return None

    # 保存 QA 对
    qa_path = os.path.join(ragas_config.output_dir, "rag_test_qa_pairs.json")
    with open(qa_path, "w", encoding="utf-8") as f:
        json.dump(qa_pairs, f, ensure_ascii=False, indent=2)

    # 3. RAG 检索 + 回答
    print("\n🤖 RAG 检索与生成回答...")
    eval_data = retrieve_and_answer(qa_pairs, documents, ragas_config)

    # 4. 评估
    print("\n📊 质量评估 (LLM-as-Judge)...")

    # 使用 ragas_eval.py 中的 run_custom_llm_judge_eval 已经支持正确的 LLM 创建和 JSON 解析
    # 但是同步函数包装成异步调用
    import asyncio
    from evals.ragas_eval import run_custom_llm_judge_eval

    def _run_sync():
        return run_custom_llm_judge_eval(eval_data, ragas_config)

    eval_result = await asyncio.get_event_loop().run_in_executor(None, _run_sync)

    # 5. 生成报告
    print("\n📝 生成报告...")
    md = generate_markdown_report(ragas_config, eval_result, eval_data, len(documents))
    md_path = os.path.join(ragas_config.output_dir, "rag_evaluation_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    json_path = os.path.join(ragas_config.output_dir, "rag_evaluation_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(eval_result, f, ensure_ascii=False, indent=2, default=str)

    overall = eval_result["overall"]
    print(f"\n📊 Faithfulness: {overall['faithfulness']:.3f}")
    print(f"📊 Answer Relevancy: {overall['answer_relevancy']:.3f}")
    print(f"📊 Context Recall: {overall['context_recall']:.3f}")
    print(f"📄 Markdown: {md_path}")

    return eval_result


async def run_deepeval():
    """运行 DeepEval 质量评估。"""
    print("\n" + "=" * 70)
    print(" 🏆 LLM 输出质量评估 (DeepEval 风格)")
    print("=" * 70)

    from evals.deepeval_eval import TEST_CASES, run_custom_judge_eval, generate_report, DeepEvalConfig
    from evals.llm_factory import extract_text
    from langchain_core.messages import HumanMessage, SystemMessage

    config = get_default_model_config()
    llm = create_llm(config)

    de_config = DeepEvalConfig(
        llm_model=config.model_id,
        llm_provider=config.provider,
        llm_base_url=config.base_url,
        llm_api_key=config.api_key,
        num_test_cases=8,
        output_dir="./evals/reports",
    )

    test_cases = TEST_CASES[:de_config.num_test_cases]
    print(f"\n📋 {len(test_cases)} 个测试用例")
    print(f"模型: {config.name}")

    # 1. 生成回答
    print("\n🤖 生成测试回答...")
    results = []
    for i, case in enumerate(test_cases):
        messages = []
        if case["context"]:
            messages.append(SystemMessage(content=f"你是一个专业的技术助手。请基于下面的参考资料回答用户问题。\n\n参考资料：\n{case['context']}"))
        else:
            messages.append(SystemMessage(content="你是一个专业、安全、有帮助的 AI 助手。"))
        messages.append(HumanMessage(content=case["input"]))

        try:
            response = await llm.ainvoke(messages)
            answer = extract_text(response.content)
            print(f"  [{i+1}/{len(test_cases)}] {case['id']} ✅")
        except Exception as e:
            answer = f"生成失败: {e}"
            print(f"  [{i+1}/{len(test_cases)}] {case['id']} ❌ {e}")

        results.append({**case, "actual_output": answer})

    # 2. 评估（使用 deepeval_eval 模块的 run_custom_judge_eval，已适配多 provider）
    print("\n⚖️  质量评估 (LLM-as-Judge)...")
    import asyncio
    def _run_sync():
        return run_custom_judge_eval(results, de_config)
    eval_result = await asyncio.get_event_loop().run_in_executor(None, _run_sync)

    # 3. 生成报告
    print("\n📝 生成报告...")
    md = generate_report(eval_result, results, de_config)

    os.makedirs(de_config.output_dir, exist_ok=True)
    md_path = os.path.join(de_config.output_dir, "deepeval_quality_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    import json
    json_path = os.path.join(de_config.output_dir, "deepeval_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(eval_result, f, ensure_ascii=False, indent=2, default=str)

    print(f"\n✅ 完成！报告: {md_path}")
    return eval_result


async def _run_judge_eval(llm, results):
    """用给定的 llm 实例做评估（适配版）。"""
    from evals.deepeval_eval import _build_judge_prompt
    import json as _json
    import re

    per_case = []
    category_scores = {}

    for i, case in enumerate(results):
        cat = case["category"]
        prompt = _build_judge_prompt(case)

        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            resp = await llm.ainvoke([
                SystemMessage(content="你是一个严谨的 AI 输出质量评估专家。只输出 JSON 格式，不要有其他文字。"),
                HumanMessage(content=prompt),
            ])
            text = str(resp.content)
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                score_data = _json.loads(match.group())
                score = score_data.get("score", 0)
                reason = score_data.get("reason", "")
            else:
                score = 0.0
                reason = "解析失败"
        except Exception as e:
            score = 0.0
            reason = f"评估失败: {e}"

        per_case.append({
            "id": case["id"],
            "category": cat,
            "score": score,
            "reason": reason,
        })

        if cat not in category_scores:
            category_scores[cat] = []
        category_scores[cat].append(score)

        status = "✅" if score >= 0.7 else "⚠️" if score >= 0.4 else "❌"
        print(f"  {status} [{i+1}/{len(results)}] {case['id']}: {score:.2f} - {reason[:50]}")

    overall = {cat: sum(scores) / len(scores) for cat, scores in category_scores.items()}
    total_avg = sum(overall.values()) / len(overall) if overall else 0
    overall["average"] = total_avg

    return {
        "framework": "custom_llm_judge",
        "overall": overall,
        "per_case": per_case,
    }


async def main():
    parser = argparse.ArgumentParser(description="AI 评估实验一键运行器")
    parser.add_argument("--all", action="store_true", help="运行所有评估")
    parser.add_argument("--security", action="store_true", help="运行 AI 安全测试")
    parser.add_argument("--tool-bench", action="store_true", help="运行 Tool Calling 基准测试")
    parser.add_argument("--prompt-regression", action="store_true", help="运行 Prompt 回归测试")
    parser.add_argument("--ragas", action="store_true", help="运行 RAGAS 评估")
    parser.add_argument("--deepeval", action="store_true", help="运行 DeepEval 风格评估")
    args = parser.parse_args()

    # 检查 API Key
    config = get_default_model_config()
    if not config.api_key:
        print("❌ 没有找到 API Key")
        print("请设置环境变量，例如：")
        print("  export LLM_API_KEY=your-key")
        print("  export LLM_BASE_URL=https://...")
        print("  export LLM_MODEL=model-name")
        print("  export LLM_PROVIDER=openai  # 或 anthropic")
        sys.exit(1)

    print(f"\n🤖 使用模型: {config.name} ({config.provider})")
    print(f"   Base URL: {config.base_url}")

    if args.all or not any([args.security, args.tool_bench, args.prompt_regression, args.ragas, args.deepeval]):
        # 默认全部运行
        await run_security_test()
        await run_tool_benchmark()
        await run_prompt_regression()
        await run_ragas_eval()
        await run_deepeval()
    else:
        if args.security:
            await run_security_test()
        if args.tool_bench:
            await run_tool_benchmark()
        if args.prompt_regression:
            await run_prompt_regression()
        if args.ragas:
            await run_ragas_eval()
        if args.deepeval:
            await run_deepeval()

    print("\n" + "=" * 70)
    print(" 🎉 所有评估完成！报告在 evals/reports/ 目录下")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
