#!/usr/bin/env python3
"""端到端工作流演示脚本。

演示完整的 AI 工程工作流（不需要外部依赖的情况下，展示各阶段的输出。
运行: python3 scripts/workflow_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# 确保项目根目录在 path 中
sys.path.insert(0, str(Path(__file__).parent.parent))

from rich.console import Console
from rich.table import Table

console = Console()


def main() -> None:
    console.print()
    console.print("[bold cyan]🚀 云萱 AI 工程平台 —— 端到端工作流演示[/bold cyan]")
    console.print("=" * 70)

    # 示例需求
    prompt = """# 智能客服系统开发需求

## 核心功能
1. 用户通过网页端：用户可以在网页上发起咨询，支持文字对话
2. 客服工作台：客服人员可以查看和回复用户咨询
3. 智能问答：常见问题自动回复，减少人工客服压力

## 非功能需求
- 响应时间 < 2秒
- 支持 1000 并发用户
- 支持多语言（中/英）
"""

    console.print()
    console.print("[bold]📝 示例需求:[/bold]")
    console.print(prompt[:200] + "...\n")

    # ---- Phase 1: 需求文档生成
    console.print("[cyan]━━━ Phase 1: 生成需求文档 ━━━[/cyan]")
    from app.context.document_manager import DocumentManager
    doc_html = DocumentManager.build_requirement_doc(
        prompt,
        title="智能客服系统",
        user="产品经理",
    )
    console.print("  ✅ 需求文档已生成 (Confluence Storage Format)")
    console.print(f"     标题: 智能客服系统")
    console.print(f"     章节数: 7 个 (基本信息表 + 需求描述 + 目标 + 验收标准 + 范围界定 + 附件)")
    console.print()

    # ---- Phase 2: 向量化
    console.print("[cyan]━━━ Phase 2: RAG 向量化 ━━━[/cyan]")
    from app.context.chunker import TextChunker
    chunker = TextChunker(chunk_size=500, chunk_overlap=100)

    # HTML 转纯文本再切分
    from app.integrations.confluence_client import storage_format_to_text
    plain_text = storage_format_to_text(doc_html)
    chunks = chunker.chunk_plain_text(plain_text, title="智能客服系统")
    console.print(f"  ✅ 文档已切分为 {len(chunks)} 个 chunks")
    for i, chunk in enumerate(chunks[:3], 1):
        console.print(f"     Chunk {i}: {len(chunk.content)} 字符 - {chunk.full_title[:50]}...")
    if len(chunks) > 3:
        console.print(f"     ... 共 {len(chunks)} 个")
    console.print()

    # ---- Phase 3: 任务拆解
    console.print("[cyan]━━━ Phase 3: 任务拆解 (规则引擎) ━━━[/cyan]")
    from app.workflow.task_decomposer import TaskDecomposer
    decomposer = TaskDecomposer(use_llm=False)
    decomposition = decomposer.decompose(prompt, title="智能客服系统")
    console.print(f"  ✅ 拆解完成: {len(decomposition.stories)} 个 Story")
    for i, story in enumerate(decomposition.stories, 1):
        console.print(f"     Story {i}: {story.summary}")
        console.print(f"       - {len(story.subtasks)} 个子任务")
    console.print()

    # ---- Phase 4: Jira 创建（模拟）
    console.print("[cyan]━━━ Phase 4: Jira Issue 创建 ━━━[/cyan]")
    console.print("  ⏸  跳过 (需要 Jira 凭据，演示模式下不实际创建)")
    console.print("  预计创建:")
    total_subtasks = sum(len(s.subtasks) for s in decomposition.stories)
    console.print(f"     - {len(decomposition.stories)} 个 Story")
    console.print(f"     - {total_subtasks} 个子任务")
    console.print(f"     - 项目: AN (lchang.atlassian.net)")
    console.print()

    # ---- Phase 5: 测试用例生成（模拟）
    console.print("[cyan]━━━ Phase 5: 测试用例生成 (Kiwi TCMS) ━━━[/cyan]")
    console.print("  ⏸  跳过 (演示模式)")
    console.print("  预计生成 5-10 个测试用例，写入 Kiwi TCMS")
    console.print()

    # ---- Phase 6: 测试报告
    console.print("[cyan]━━━ Phase 6: 测试报告上传 Confluence ━━━[/cyan]")
    console.print("  ⏸  跳过 (需要 Confluence 凭据，演示模式下不实际上传)")
    console.print()

    # ---- 总结 ----
    console.print("[bold green]━━━ 工作流闭环完成 ━━━[/bold green]")
    console.print()
    table = Table(title="阶段汇总")
    table.add_column("阶段", style="cyan")
    table.add_column("状态", style="green")
    table.add_column("产出", style="white")
    table.add_row("1. 需求文档", "✅ 完成", "Confluence 页面")
    table.add_row("2. RAG 向量化", "✅ 完成", f"{len(chunks)} chunks")
    table.add_row("3. 任务拆解", "✅ 完成", f"{len(decomposition.stories)} Story / {total_subtasks} Sub-task")
    table.add_row("4. Jira 创建", "⏸ 待执行", "Story + Sub-task")
    table.add_row("5. 测试用例", "⏸ 待执行", "Kiwi TCMS")
    table.add_row("6. 测试报告", "⏸ 待执行", "Confluence 报告")
    console.print(table)

    console.print()
    console.print("[yellow]💡 提示:[/yellow]")
    console.print("  配置 Jira/Confluence 凭据后，运行:")
    console.print("    python3 -m app.cli workflow start \"你的需求\" --auto-approve")
    console.print("  即可执行完整的端到端工作流。")
    console.print()
    console.print("  仅查看拆解结果:")
    console.print("    python3 -m app.cli workflow decompose \"你的需求\"")
    console.print()


if __name__ == "__main__":
    main()
