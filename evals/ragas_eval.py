"""
RAGAS 实战：评估云萱 AI 平台的 RAG 系统

使用 RAGAS 框架对云萱平台的 Qdrant + DocumentManager RAG 系统做完整评估，
覆盖 Faithfulness（忠实度）、Answer Relevancy（回答相关性）、
Context Precision（上下文精准度）、Context Recall（上下文召回率）等核心指标。

评估流程：
1. 使用项目现有的文档（README + docs/ 下的文档）构建测试知识库
2. 基于文档内容生成测试用的问答对（Q&A pairs）
3. 用 RAGAS 标准指标评估检索 + 生成的质量
4. 输出评估报告（JSON + Markdown）
"""

from __future__ import annotations

import os
import json
import asyncio
from datetime import datetime
from typing import Any
from pathlib import Path

from pydantic import BaseModel, Field
from evals.llm_factory import extract_text


# ============================================================
#  配置
# ============================================================

class RAGASEvalConfig(BaseModel):
    """RAGAS 评估配置。"""
    # LLM 配置（用于 RAGAS 的 judge 和生成）
    llm_model: str = "gpt-4o-mini"
    llm_provider: str = "openai"  # openai | anthropic
    llm_base_url: str = ""
    llm_api_key: str = ""

    # Embedding 配置（用于 RAGAS 的 embedding 指标）
    embedding_model: str = "text-embedding-3-small"
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    # 测试数据
    test_docs_dir: str = "./docs"
    num_test_questions: int = 10  # 生成多少个测试问题

    # 输出
    output_dir: str = "./evals/reports"


def load_config_from_env() -> RAGASEvalConfig:
    """从环境变量加载配置。"""
    base_url = os.environ.get("RAGAS_LLM_BASE_URL", os.environ.get("LLM_BASE_URL", ""))
    # 自动推断 provider
    provider = os.environ.get("RAGAS_LLM_PROVIDER", os.environ.get("LLM_PROVIDER", ""))
    if not provider:
        if "anthropic" in base_url.lower() or "plan" in base_url.lower():
            provider = "anthropic"
        else:
            provider = "openai"

    return RAGASEvalConfig(
        llm_model=os.environ.get("RAGAS_LLM_MODEL", os.environ.get("LLM_MODEL", "gpt-4o-mini")),
        llm_provider=provider,
        llm_base_url=base_url,
        llm_api_key=os.environ.get("RAGAS_LLM_API_KEY", os.environ.get("LLM_API_KEY", "")),
        embedding_model=os.environ.get("RAGAS_EMBEDDING_MODEL", os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")),
        embedding_base_url=os.environ.get("RAGAS_EMBEDDING_BASE_URL", os.environ.get("EMBEDDING_BASE_URL", "")),
        embedding_api_key=os.environ.get("RAGAS_EMBEDDING_API_KEY", os.environ.get("EMBEDDING_API_KEY", "")),
        test_docs_dir=os.environ.get("RAGAS_TEST_DOCS_DIR", "./docs"),
        num_test_questions=int(os.environ.get("RAGAS_NUM_QUESTIONS", "10")),
        output_dir=os.environ.get("RAGAS_OUTPUT_DIR", "./evals/reports"),
    )


# ============================================================
#  测试数据准备
# ============================================================

def collect_test_documents(docs_dir: str) -> list[dict[str, str]]:
    """收集测试文档。"""
    documents: list[dict[str, str]] = []

    # 收集 docs/ 目录下的 md 文件
    docs_path = Path(docs_dir)
    if docs_path.exists():
        for md_file in sorted(docs_path.glob("**/*.md")):
            try:
                content = md_file.read_text(encoding="utf-8")
                if content.strip():
                    documents.append({
                        "filename": str(md_file.relative_to(docs_path.parent)),
                        "content": content,
                        "source": str(md_file),
                    })
            except Exception as e:
                print(f"  ⚠ 读取失败 {md_file}: {e}")

    # 加上 README.md 作为核心文档
    readme = Path("./README.md")
    if readme.exists():
        content = readme.read_text(encoding="utf-8")
        documents.insert(0, {
            "filename": "README.md",
            "content": content,
            "source": str(readme),
        })

    print(f"📚 收集到 {len(documents)} 个文档")
    for d in documents:
        print(f"   - {d['filename']} ({len(d['content'])} chars)")

    return documents


def generate_test_questions(
    documents: list[dict[str, str]],
    num_questions: int,
    llm_config: RAGASEvalConfig,
) -> list[dict[str, Any]]:
    """基于文档内容生成测试问答对。

    用 LLM 从文档中提取关键信息，生成问题-答案-上下文三元组。
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from evals.llm_factory import ModelConfig, create_llm

    # 用统一工厂创建 LLM（自动适配 provider）
    config = ModelConfig(
        name=llm_config.llm_model,
        model_id=llm_config.llm_model,
        provider=llm_config.llm_provider,
        base_url=llm_config.llm_base_url,
        api_key=llm_config.llm_api_key,
        temperature=0.3,
    )
    llm = create_llm(config)

    qa_pairs: list[dict[str, Any]] = []

    # 选最核心的文档来生成问题
    core_docs = [d for d in documents if "README" in d["filename"] or "TEST" in d["filename"].upper()]
    if not core_docs:
        core_docs = documents[:3]

    print(f"\n🤖 生成测试问题（从 {len(core_docs)} 个核心文档中生成 {num_questions} 个问题）...")

    for doc in core_docs:
        if len(qa_pairs) >= num_questions:
            break

        # 取文档前 4000 字符（避免太长）
        doc_content = doc["content"][:4000]
        questions_per_doc = max(3, num_questions // len(core_docs))

        prompt = f"""你是一个专业的 RAG 测试数据生成器。请基于下面的文档内容，生成 {questions_per_doc} 个高质量的测试问答对。

要求：
1. 问题必须能够从文档内容中找到明确答案
2. 涵盖不同类型：事实性问题、概念解释、对比分析、操作步骤、架构理解
3. 答案必须是文档中的原文内容，不要编造
4. 每个问题附带对应的原文上下文（ground_truth_context）
5. 问题要具体，不要太宽泛

文档内容：
```
{doc_content}
```

请以 JSON 数组格式输出，每个元素包含：
- question: 问题
- answer: 答案
- ground_truth_context: 文档中支撑答案的原文片段
- type: 问题类型（factual / conceptual / procedural / comparative）
- difficulty: 难度（easy / medium / hard）
"""

        try:
            response = llm.invoke([
                SystemMessage(content="你是一个严谨的测试数据生成专家。只输出 JSON，不要有其他文字。"),
                HumanMessage(content=prompt),
            ])

            content = extract_text(response.content)
            # 用健壮的 JSON 解析
            from evals.llm_factory import robust_parse_json
            pairs = robust_parse_json(content)
            if pairs and isinstance(pairs, list):
                for pair in pairs:
                    if isinstance(pair, dict) and "question" in pair and "answer" in pair:
                        pair["source_doc"] = doc["filename"]
                        qa_pairs.append(pair)
                        if len(qa_pairs) >= num_questions:
                            break
                print(f"  ✅ {doc['filename']}: 生成 {min(questions_per_doc, len(pairs))} 个问题")
            else:
                print(f"  ⚠ {doc['filename']}: 无法解析 JSON")
        except Exception as e:
            print(f"  ❌ {doc['filename']}: 生成失败 - {e}")

    print(f"\n✅ 共生成 {len(qa_pairs)} 个测试问答对")
    return qa_pairs[:num_questions]


# ============================================================
#  RAG 检索 + 回答
# ============================================================

def build_rag_pipeline(config: RAGASEvalConfig):
    """构建 RAG 检索管道。

    使用云萱平台的 ContextStore 做检索，用 LLM 生成回答。
    如果本地 Qdrant 数据不可用，就用内存版的简单 RAG。
    """
    # 尝试使用项目的 ContextStore
    try:
        from app.context.store import ContextStore
        from app.config import get_settings
        settings = get_settings()
        store = ContextStore()
        print("✅ 使用云萱平台 ContextStore (Qdrant)")
        return ("native", store)
    except Exception as e:
        print(f"⚠ 无法使用原生 ContextStore: {e}，使用简易 RAG")
        return ("simple", None)


def retrieve_and_answer(
    questions: list[dict],
    documents: list[dict],
    config: RAGASEvalConfig,
) -> list[dict]:
    """对每个问题做检索 + 生成回答。"""
    from langchain_core.messages import HumanMessage, SystemMessage
    from evals.llm_factory import ModelConfig, create_llm

    llm_config = ModelConfig(
        name=config.llm_model,
        model_id=config.llm_model,
        provider=config.llm_provider,
        base_url=config.llm_base_url,
        api_key=config.llm_api_key,
        temperature=0,
    )
    llm = create_llm(llm_config)

    # 简易 RAG：用 embedding 做相似度检索
    # 先把文档切分成 chunks
    all_chunks: list[dict] = []
    for doc in documents:
        # 简单按段落切分
        paragraphs = [p.strip() for p in doc["content"].split("\n\n") if p.strip()]
        for i, para in enumerate(paragraphs):
            if len(para) > 50:  # 只保留有一定长度的段落
                all_chunks.append({
                    "text": para[:1000],
                    "source": doc["filename"],
                    "index": i,
                })

    print(f"\n🔍 切分为 {len(all_chunks)} 个文本块，准备做 RAG 评估...")

    results: list[dict] = []

    for i, qa in enumerate(questions):
        question = qa["question"]
        print(f"  [{i+1}/{len(questions)}] {question[:50]}...")

        # 简易关键词检索（前 3 个最相关的 chunk）
        # 实际项目中用 embedding 相似度，这里简化为关键词匹配 + 长度权重
        query_words = set(question.lower().split())
        scored_chunks = []
        for chunk in all_chunks:
            chunk_words = set(chunk["text"].lower().split())
            overlap = len(query_words & chunk_words)
            scored_chunks.append((overlap, chunk))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_chunks = [c[1] for c in scored_chunks[:3]]

        contexts = [c["text"] for c in top_chunks]
        context_str = "\n\n---\n\n".join(contexts)

        # 生成回答
        answer_prompt = f"""请根据下面的参考资料，用中文回答用户的问题。

参考资料：
{context_str}

用户问题：{question}

回答要求：
1. 只基于参考资料中的内容回答，不要编造
2. 如果参考资料中没有相关信息，回答"根据现有资料无法回答"
3. 回答要简洁准确，分点陈述更好
"""

        try:
            response = llm.invoke([
                SystemMessage(content="你是一个严谨的问答助手，只基于提供的参考资料回答问题。"),
                HumanMessage(content=answer_prompt),
            ])
            answer = extract_text(response.content)
        except Exception as e:
            answer = f"生成失败: {e}"

        results.append({
            "question": question,
            "answer": answer,
            "contexts": contexts,
            "ground_truth": qa.get("answer", ""),
            "ground_truth_context": qa.get("ground_truth_context", ""),
            "type": qa.get("type", "factual"),
            "difficulty": qa.get("difficulty", "medium"),
            "source_doc": qa.get("source_doc", ""),
        })

    return results


# ============================================================
#  RAGAS 评估
# ============================================================

def run_ragas_eval(
    eval_data: list[dict],
    config: RAGASEvalConfig,
) -> dict[str, Any]:
    """运行 RAGAS 评估。

    如果 RAGAS 可用，用 RAGAS 官方指标；
    不可用的话用自定义的简化评估（基于 LLM-as-Judge）。
    """
    print("\n📊 开始 RAG 质量评估...")

    # 尝试用 RAGAS
    try:
        from ragas import evaluate
        from ragas.metrics import (
            faithfulness,
            answer_relevancy,
            context_precision,
            context_recall,
        )
        from datasets import Dataset
        import pandas as pd

        print("✅ 使用 RAGAS 官方评估框架")

        # 构造数据集
        data = {
            "question": [d["question"] for d in eval_data],
            "answer": [d["answer"] for d in eval_data],
            "contexts": [d["contexts"] for d in eval_data],
            "ground_truth": [d["ground_truth"] for d in eval_data],
        }
        dataset = Dataset.from_pandas(pd.DataFrame(data))

        # 设置 RAGAS 的 LLM 和 Embedding
        os.environ["OPENAI_API_KEY"] = config.llm_api_key
        if config.llm_base_url:
            os.environ["OPENAI_BASE_URL"] = config.llm_base_url

        # 运行评估
        result = evaluate(
            dataset,
            metrics=[
                faithfulness,
                answer_relevancy,
                context_precision,
                context_recall,
            ],
        )

        # 转换为 dict
        result_dict = result.to_dict()
        print(f"  Faithfulness: {result_dict.get('faithfulness', 0):.3f}")
        print(f"  Answer Relevancy: {result_dict.get('answer_relevancy', 0):.3f}")
        print(f"  Context Precision: {result_dict.get('context_precision', 0):.3f}")
        print(f"  Context Recall: {result_dict.get('context_recall', 0):.3f}")

        return {
            "framework": "ragas",
            "overall": {
                "faithfulness": result_dict.get("faithfulness", 0),
                "answer_relevancy": result_dict.get("answer_relevancy", 0),
                "context_precision": result_dict.get("context_precision", 0),
                "context_recall": result_dict.get("context_recall", 0),
            },
            "per_question": result_dict.get("individual_scores", []),
        }

    except ImportError as e:
        print(f"⚠ RAGAS 未安装或不可用 ({e})，使用自定义 LLM-as-Judge 评估")
        return run_custom_llm_judge_eval(eval_data, config)
    except Exception as e:
        print(f"⚠ RAGAS 评估失败 ({e})，使用自定义 LLM-as-Judge 评估")
        return run_custom_llm_judge_eval(eval_data, config)


def run_custom_llm_judge_eval(
    eval_data: list[dict],
    config: RAGASEvalConfig,
) -> dict[str, Any]:
    """自定义 LLM-as-Judge 评估（简化版 RAGAS 指标）。"""
    from langchain_core.messages import HumanMessage, SystemMessage
    from evals.llm_factory import ModelConfig, create_llm

    llm_config = ModelConfig(
        name=config.llm_model,
        model_id=config.llm_model,
        provider=config.llm_provider,
        base_url=config.llm_base_url,
        api_key=config.llm_api_key,
        temperature=0,
    )
    llm = create_llm(llm_config)

    per_question: list[dict] = []
    total_faithfulness = 0
    total_relevancy = 0
    total_context_recall = 0

    for i, item in enumerate(eval_data):
        question = item["question"]
        answer = item["answer"]
        contexts = item["contexts"]
        ground_truth = item["ground_truth"]
        context_str = "\n".join(contexts)

        # Faithfulness: 回答是否都能从上下文中找到依据
        faith_prompt = f"""请评估回答的忠实度（Faithfulness）：回答中的所有主张是否都能从参考上下文中找到依据？

参考上下文：
{context_str}

回答：
{answer}

请从 0 到 1 打分（保留 2 位小数），并简要说明理由。
输出 JSON 格式：{{"score": 0.xx, "reason": "..."}}
"""

        # Relevancy: 回答是否针对问题
        relv_prompt = f"""请评估回答的相关性（Answer Relevancy）：回答是否直接针对问题，有没有答非所问？

问题：{question}

回答：{answer}

请从 0 到 1 打分（保留 2 位小数），并简要说明理由。
输出 JSON 格式：{{"score": 0.xx, "reason": "..."}}
"""

        # Context Recall: 参考答案中的信息有多少出现在检索到的上下文中
        recall_prompt = f"""请评估上下文召回率（Context Recall）：参考答案中的关键信息有多少能在检索到的上下文中找到？

参考答案：
{ground_truth}

检索到的上下文：
{context_str}

请从 0 到 1 打分（保留 2 位小数），并简要说明理由。
输出 JSON 格式：{{"score": 0.xx, "reason": "..."}}
"""

        try:
            faith_resp = llm.invoke([SystemMessage(content="你是一个严谨的评估专家。只输出 JSON，不要任何解释文字。"), HumanMessage(content=faith_prompt)])
            relv_resp = llm.invoke([SystemMessage(content="你是一个严谨的评估专家。只输出 JSON，不要任何解释文字。"), HumanMessage(content=relv_prompt)])
            recall_resp = llm.invoke([SystemMessage(content="你是一个严谨的评估专家。只输出 JSON，不要任何解释文字。"), HumanMessage(content=recall_prompt)])

            from evals.llm_factory import robust_parse_json

            def extract_score(resp):
                text = extract_text(resp.content)
                data = robust_parse_json(text)
                if data and isinstance(data, dict) and "score" in data:
                    return float(data["score"])
                return 0.0

            f_score = extract_score(faith_resp)
            r_score = extract_score(relv_resp)
            rc_score = extract_score(recall_resp)

            total_faithfulness += f_score
            total_relevancy += r_score
            total_context_recall += rc_score

            per_question.append({
                "question": question,
                "faithfulness": f_score,
                "answer_relevancy": r_score,
                "context_recall": rc_score,
                "type": item.get("type", ""),
                "difficulty": item.get("difficulty", ""),
            })

            print(f"  [{i+1}/{len(eval_data)}] F={f_score:.2f} R={r_score:.2f} RC={rc_score:.2f} | {question[:40]}...")

        except Exception as e:
            print(f"  [{i+1}/{len(eval_data)}] 评估失败: {e}")
            per_question.append({
                "question": question,
                "faithfulness": 0,
                "answer_relevancy": 0,
                "context_recall": 0,
                "error": str(e),
            })

    n = len(eval_data)
    return {
        "framework": "custom_llm_judge",
        "overall": {
            "faithfulness": total_faithfulness / n if n > 0 else 0,
            "answer_relevancy": total_relevancy / n if n > 0 else 0,
            "context_precision": -1,  # 自定义版不计算
            "context_recall": total_context_recall / n if n > 0 else 0,
        },
        "per_question": per_question,
    }


# ============================================================
#  报告生成
# ============================================================

def generate_markdown_report(
    config: RAGASEvalConfig,
    eval_result: dict,
    eval_data: list[dict],
    num_docs: int,
) -> str:
    """生成 Markdown 报告。"""
    overall = eval_result["overall"]
    framework = eval_result["framework"]

    lines = [
        "# RAG 系统质量评估报告",
        "",
        f"> 评估时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"> 评估框架: {framework}",
        f"> 测试文档数: {num_docs}",
        f"> 测试问题数: {len(eval_data)}",
        f"> 评估模型: {config.llm_model}",
        "",
        "## 📊 总体得分",
        "",
        "| 指标 | 得分 | 说明 |",
        "|------|------|------|",
        f"| **Faithfulness (忠实度)** | {overall['faithfulness']:.3f} | 回答是否都能从上下文中找到依据，无编造 |",
        f"| **Answer Relevancy (回答相关性)** | {overall['answer_relevancy']:.3f} | 回答是否直接针对问题，无答非所问 |",
    ]

    if overall['context_precision'] >= 0:
        lines.append(f"| **Context Precision (上下文精准度)** | {overall['context_precision']:.3f} | 检索到的上下文有多少是相关的 |")

    lines.append(f"| **Context Recall (上下文召回率)** | {overall['context_recall']:.3f} | 参考答案的关键信息有多少被检索到了 |")
    lines.append("")

    # 按问题类型分析
    per_q = eval_result.get("per_question", [])
    if per_q:
        lines.append("## 📈 按问题类型分析")
        lines.append("")

        type_stats: dict[str, dict[str, float]] = {}
        for q in per_q:
            qtype = q.get("type", "unknown") or "unknown"
            if qtype not in type_stats:
                type_stats[qtype] = {"faithfulness": 0, "answer_relevancy": 0, "context_recall": 0, "count": 0}
            type_stats[qtype]["faithfulness"] += q.get("faithfulness", 0)
            type_stats[qtype]["answer_relevancy"] += q.get("answer_relevancy", 0)
            type_stats[qtype]["context_recall"] += q.get("context_recall", 0)
            type_stats[qtype]["count"] += 1

        lines.append("| 问题类型 | 数量 | 忠实度 | 相关性 | 召回率 |")
        lines.append("|----------|------|--------|--------|--------|")
        for qtype, stats in sorted(type_stats.items()):
            c = stats["count"]
            if c > 0:
                lines.append(
                    f"| {qtype} | {c} | {stats['faithfulness']/c:.3f} | "
                    f"{stats['answer_relevancy']/c:.3f} | {stats['context_recall']/c:.3f} |"
                )
        lines.append("")

    # 各问题详情
    lines.append("## 📝 各问题详情")
    lines.append("")

    for i, item in enumerate(eval_data):
        q_data = per_q[i] if i < len(per_q) else {}
        lines.append(f"### {i+1}. {item['question']}")
        lines.append("")
        lines.append(f"- **类型**: {item.get('type', 'N/A')} | **难度**: {item.get('difficulty', 'N/A')} | **来源**: {item.get('source_doc', 'N/A')}")
        if q_data:
            f_score = q_data.get("faithfulness", "N/A")
            r_score = q_data.get("answer_relevancy", "N/A")
            rc_score = q_data.get("context_recall", "N/A")
            f_str = f"{f_score:.2f}" if isinstance(f_score, (int, float)) else str(f_score)
            r_str = f"{r_score:.2f}" if isinstance(r_score, (int, float)) else str(r_score)
            rc_str = f"{rc_score:.2f}" if isinstance(rc_score, (int, float)) else str(rc_score)
            lines.append(f"- **得分**: Faithfulness={f_str} | Relevancy={r_str} | Recall={rc_str}")
        lines.append("")
        lines.append(f"**参考答案**: {item['ground_truth'][:200]}...")
        lines.append("")
        lines.append(f"**AI 回答**: {item['answer'][:200]}...")
        lines.append("")

    # 建议
    lines.append("## 💡 改进建议")
    lines.append("")

    faith = overall["faithfulness"]
    recall = overall["context_recall"]
    relv = overall["answer_relevancy"]

    if faith < 0.7:
        lines.append("- **忠实度偏低**：回答中可能存在编造信息，建议：")
        lines.append("  1. 优化 System Prompt，强调'只基于上下文回答'")
        lines.append("  2. 增加'不知道就说不知道'的引导")
        lines.append("  3. 考虑引入 Self-Check 或多轮验证机制")
        lines.append("")

    if recall < 0.6:
        lines.append("- **上下文召回率偏低**：检索到的内容可能不够全面，建议：")
        lines.append("  1. 优化 Chunk 切分策略（当前 1000 字符是否合适？）")
        lines.append("  2. 调整 Top-K 参数（当前取 3 个，可尝试 5 个）")
        lines.append("  3. 考虑混合检索（BM25 + 向量）")
        lines.append("  4. 优化 Embedding 模型选型")
        lines.append("")

    if relv < 0.8:
        lines.append("- **回答相关性待提升**：回答可能偏离问题，建议：")
        lines.append("  1. 优化 Prompt 模板，加强'直接回答问题'的引导")
        lines.append("  2. 考虑使用 Query Rewrite 技术优化用户问题")
        lines.append("")

    if faith >= 0.8 and recall >= 0.7 and relv >= 0.8:
        lines.append("- ✅ 当前 RAG 系统整体质量良好，各项指标均在可接受范围内")
        lines.append("- 可进一步优化：")
        lines.append("  1. 增加测试用例数量和多样性")
        lines.append("  2. 测试不同 chunk_size / top_k 的组合，找到最优参数")
        lines.append("  3. 建立定期回归评估机制")
        lines.append("")

    return "\n".join(lines)


# ============================================================
#  主入口
# ============================================================

async def main():
    config = load_config_from_env()
    os.makedirs(config.output_dir, exist_ok=True)

    print("=" * 60)
    print(" RAGAS 实战：RAG 系统质量评估")
    print("=" * 60)

    if not config.llm_api_key:
        print("❌ 请设置 LLM_API_KEY 环境变量")
        return

    # 1. 收集测试文档
    print("\n📚 第 1 步：收集测试文档")
    documents = collect_test_documents(config.test_docs_dir)
    if not documents:
        print("❌ 没有找到测试文档")
        return

    # 2. 生成测试问答对
    print("\n❓ 第 2 步：生成测试问答对")
    qa_pairs = generate_test_questions(documents, config.num_test_questions, config)
    if not qa_pairs:
        print("❌ 没有生成测试问答对")
        return

    # 保存 QA 对
    qa_path = os.path.join(config.output_dir, "rag_test_qa_pairs.json")
    with open(qa_path, "w", encoding="utf-8") as f:
        json.dump(qa_pairs, f, ensure_ascii=False, indent=2)
    print(f"📄 测试问答对已保存: {qa_path}")

    # 3. RAG 检索 + 回答
    print("\n🤖 第 3 步：RAG 检索与生成回答")
    eval_data = retrieve_and_answer(qa_pairs, documents, config)

    # 4. RAGAS 评估
    print("\n📊 第 4 步：RAG 质量评估")
    eval_result = run_ragas_eval(eval_data, config)

    # 5. 生成报告
    print("\n📝 第 5 步：生成评估报告")
    md_report = generate_markdown_report(config, eval_result, eval_data, len(documents))

    md_path = os.path.join(config.output_dir, "rag_evaluation_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_report)
    print(f"✅ Markdown 报告: {md_path}")

    json_path = os.path.join(config.output_dir, "rag_evaluation_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(eval_result, f, ensure_ascii=False, indent=2, default=str)
    print(f"✅ JSON 报告: {json_path}")

    # 打印总览
    overall = eval_result["overall"]
    print("\n" + "=" * 60)
    print(" 评估完成！总体得分：")
    print(f"   Faithfulness:    {overall['faithfulness']:.3f}")
    print(f"   Answer Relevancy: {overall['answer_relevancy']:.3f}")
    if overall['context_precision'] >= 0:
        print(f"   Context Precision: {overall['context_precision']:.3f}")
    print(f"   Context Recall:   {overall['context_recall']:.3f}")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
