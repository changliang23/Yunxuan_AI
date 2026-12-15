"""CLI 入口 —— Typer 命令行工具。"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .logging_config import setup_logging

app = typer.Typer(
    name="yunxuan",
    help="云萱 AI 原生工程 Agent 平台",
    add_completion=False,
)
console = Console()


@app.command()
def run(
    requirement: str = typer.Argument(..., help="需求描述"),
    output: str = typer.Option("workspace", "--output", "-o", help="输出目录"),
    auto_approve: bool = typer.Option(False, "--auto-approve", help="自动通过所有 HITL 节点"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细日志"),
) -> None:
    """运行完整工程工作流（快捷命令，等价于 workflow start）。"""
    setup_logging("DEBUG" if verbose else "INFO")

    from .workflow.engine import WorkflowEngine, WorkflowPhase, WorkflowPaused

    console.print(f"[bold cyan]🚀 云萱 AI 工程平台[/bold cyan]")
    console.print(f"📝 需求: {requirement[:100]}...")

    engine = WorkflowEngine(auto_approve=auto_approve)

    try:
        ctx = engine.start(requirement, title=requirement[:80])
    except WorkflowPaused:
        console.print("[yellow]⏸ 工作流暂停等待人工确认[/yellow]")
        return
    except Exception as e:
        console.print(f"[red]❌ 工作流失败: {e}[/red]")
        raise typer.Exit(1)

    console.print()
    console.print("=" * 60)
    if ctx.current_phase == WorkflowPhase.COMPLETED:
        console.print(f"✅ [green]工作流完成[/green] — {ctx.title}")
    else:
        console.print(f"⏹ [yellow]工作流暂停[/yellow] — 阶段: {ctx.current_phase.value}")
    console.print(f"🆔 工作流 ID: {ctx.workflow_id}")
    stages = list(ctx.phase_results.keys())
    console.print(f"📋 完成阶段: {' → '.join(stages)}")
    console.print("=" * 60)

    # 产出表
    table = Table(title="阶段产出")
    table.add_column("阶段", style="cyan")
    table.add_column("状态", style="green")
    table.add_column("详情", style="white")

    if ctx.confluence_page:
        page = ctx.confluence_page
        table.add_row("需求文档", "✅ 完成", page.get("url") or "本地文档")

    if ctx.chunks_count > 0:
        table.add_row("RAG 向量化", "✅ 完成", f"{ctx.chunks_count} 个 chunks")

    dec = ctx.decomposition
    if dec:
        table.add_row("任务拆解", "✅ 完成", f"{len(dec.get('stories', []))} 个 Story")

    if ctx.jira_result:
        jr = ctx.jira_result
        table.add_row(
            "任务创建",
            "✅ 完成" if jr.get("total_stories", 0) > 0 else "⚠ 未创建",
            f"{jr.get('total_stories', 0)} Story / {jr.get('total_subtasks', 0)} Sub-task",
        )

    if ctx.kiwi_result:
        kr = ctx.kiwi_result
        table.add_row("测试用例", "✅ 完成", f"{kr.get('count', 0)} 个用例")

    if ctx.test_report:
        tr = ctx.test_report
        table.add_row(
            "测试报告",
            "✅ 完成" if tr.get("success") else "⚠ 失败",
            tr.get("url") or "未上传",
        )

    console.print(table)


@app.command()
def evaluate(
    target: str = typer.Argument(..., help="待评估的状态 JSON 文件路径"),
    report_dir: str = typer.Option("reports", "--report-dir", "-r", help="报告输出目录"),
) -> None:
    """执行质量评估。"""
    setup_logging("INFO")
    from .evaluation.engine import EvaluationEngine

    console.print(f"[cyan]📊 开始评估: {target}[/cyan]")

    # 读取目标文件
    target_path = Path(target)
    if target_path.exists():
        with open(target_path, "r", encoding="utf-8") as f:
            target_data = json.load(f)
    else:
        # 简单的演示数据
        target_data = {
            "test_total": 20,
            "test_passed": 18,
            "test_failed": 2,
            "coverage": 85.0,
            "design_doc": "有设计文档",
            "file_count": 5,
            "architecture_summary": "模块化架构",
            "critical_count": 0,
            "high_count": 0,
            "medium_count": 1,
            "injection_tests_passed": True,
            "policy_compliance": True,
            "golden_passed": 9,
            "golden_total": 10,
            "regression_detected": False,
            "golden_delta": 0.05,
            "golden_tolerance": 0.1,
        }

    engine = EvaluationEngine(reports_dir=report_dir)
    report = engine.evaluate(target_data, name="quality_evaluation")

    # 保存报告
    json_path = engine.save_report(report, report_dir)
    html_path = engine.generate_html_report(report, report_dir)

    console.print()
    status = "[green]通过[/green]" if report.passed else "[red]未通过[/red]"
    console.print(f"📊 评估结果: {status} | 综合分: {report.overall_score:.3f}")
    console.print(f"📈 通过项: {report.passed_items}/{report.total_items}")
    console.print(f"📄 JSON 报告: {json_path}")
    console.print(f"🌐 HTML 报告: {html_path}")


@app.command("security-check")
def security_check(
    text: str = typer.Argument(..., help="待检测的输入文本"),
) -> None:
    """安全输入检测。"""
    setup_logging("INFO")
    from .security.input_security import InputSecurityGuard

    guard = InputSecurityGuard()
    result = guard.check(text)

    console.print(f"🔒 安全检测结果")
    console.print(f"检测到注入: {'[red]是[/red]' if result.detected else '[green]否[/green]'}")
    console.print(f"风险评分: {result.score:.3f}")
    console.print(f"严重程度: {result.severity}")
    if result.matched_keywords:
        console.print(f"命中关键词: {', '.join(result.matched_keywords[:10])}")
    if result.reason:
        console.print(f"原因: {result.reason}")


@app.command("list-tools")
def list_tools() -> None:
    """列出可用工具。"""
    setup_logging("INFO")
    from .tools.registry import get_tool_registry

    registry = get_tool_registry()
    tools = registry.list()

    table = Table(title="已注册工具")
    table.add_column("工具名", style="cyan")
    table.add_column("权限", style="yellow")
    table.add_column("描述", style="white")

    for t in tools:
        table.add_row(t["name"], t["permission"], t["description"][:50])

    if not tools:
        console.print("[yellow]当前没有注册任何工具[/yellow]")
    else:
        console.print(table)


@app.command()
def version() -> None:
    """显示版本信息。"""
    from . import __version__
    console.print(f"[cyan]云萱 AI 原生工程 Agent 平台[/cyan] v{__version__}")


# ============================================================
#  testm —— 测试管理子命令
# ============================================================

testm_app = typer.Typer(
    name="testm",
    help="测试管理工具（Kiwi TCMS 集成）",
    add_completion=False,
)
app.add_typer(testm_app, name="testm")


@testm_app.command("list-products")
def testm_list_products() -> None:
    """列出所有产品。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        products = tm.list_products()
    except Exception as e:
        console.print(f"[red]❌ 获取产品列表失败: {e}[/red]")
        raise typer.Exit(1)

    if not products:
        console.print("[yellow]暂无产品[/yellow]")
        return

    table = Table(title="产品列表")
    table.add_column("ID", style="cyan")
    table.add_column("名称", style="white")
    table.add_column("描述", style="dim")
    for p in products:
        table.add_row(str(p.id), p.name, (p.description or "")[:50])
    console.print(table)


@testm_app.command("list-categories")
def testm_list_categories(
    product_id: int = typer.Option(0, "--product", "-p", help="产品 ID"),
) -> None:
    """列出产品的测试用例分类。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        categories = tm.list_categories(product_id)
    except Exception as e:
        console.print(f"[red]❌ 获取分类列表失败: {e}[/red]")
        raise typer.Exit(1)

    table = Table(title=f"分类列表 (产品 {product_id})")
    table.add_column("ID", style="cyan")
    table.add_column("名称", style="white")
    table.add_column("描述", style="dim")
    for c in categories:
        table.add_row(str(c.id), c.name, (c.description or "")[:50])
    console.print(table)


@testm_app.command("create-case")
def testm_create_case(
    summary: str = typer.Argument(..., help="测试用例标题"),
    product_id: int = typer.Option(0, "--product", "-p", help="产品 ID"),
    category_id: int = typer.Option(0, "--category", "-c", help="分类 ID"),
    priority: str = typer.Option("p3", "--priority", help="优先级 p1-p5"),
    text: str = typer.Option("", "--text", help="测试步骤/详情"),
    tags: str = typer.Option("", "--tags", help="标签，逗号分隔"),
) -> None:
    """创建测试用例。"""
    setup_logging("INFO")
    from .test_management import get_test_manager, TestPriority

    try:
        tm = get_test_manager()
        priority_val = TestPriority(priority.lower())
        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []

        case = tm.create_case(
            summary=summary,
            text=text,
            product_id=product_id,
            category_id=category_id,
            priority=priority_val,
            tags=tag_list,
        )
    except Exception as e:
        console.print(f"[red]❌ 创建用例失败: {e}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]✅ 测试用例创建成功[/green]")
    console.print(f"   ID: {case.id}")
    console.print(f"   标题: {case.summary}")
    console.print(f"   优先级: {case.priority.value}")


@testm_app.command("search-cases")
def testm_search_cases(
    product_id: int = typer.Option(0, "--product", "-p", help="产品 ID"),
    keyword: str = typer.Option("", "--keyword", "-k", help="关键词"),
    category_id: int = typer.Option(0, "--category", "-c", help="分类 ID"),
    limit: int = typer.Option(20, "--limit", "-n", help="返回数量"),
) -> None:
    """搜索测试用例。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        query: dict = {}
        if product_id:
            query["product"] = product_id
        if keyword:
            query["summary__icontains"] = keyword
        if category_id:
            query["category"] = category_id

        cases = tm.search_cases(query)
    except Exception as e:
        console.print(f"[red]❌ 搜索失败: {e}[/red]")
        raise typer.Exit(1)

    if not cases:
        console.print("[yellow]未找到匹配的测试用例[/yellow]")
        return

    display = cases[:limit]
    table = Table(title=f"测试用例（共 {len(cases)} 条，显示 {len(display)} 条）")
    table.add_column("ID", style="cyan")
    table.add_column("标题", style="white")
    table.add_column("优先级", style="yellow")
    table.add_column("状态", style="green")
    for c in display:
        table.add_row(str(c.id), c.summary[:60], c.priority.value, c.status.value)
    console.print(table)


@testm_app.command("create-plan")
def testm_create_plan(
    name: str = typer.Argument(..., help="测试计划名称"),
    product_id: int = typer.Option(0, "--product", "-p", help="产品 ID"),
    version_id: int = typer.Option(0, "--version", "-v", help="版本 ID"),
    description: str = typer.Option("", "--desc", help="计划描述"),
) -> None:
    """创建测试计划。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        plan = tm.create_plan(
            name=name,
            product_id=product_id,
            product_version_id=version_id,
            description=description,
        )
    except Exception as e:
        console.print(f"[red]❌ 创建测试计划失败: {e}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]✅ 测试计划创建成功[/green]")
    console.print(f"   ID: {plan.id}")
    console.print(f"   名称: {plan.name}")


@testm_app.command("create-run")
def testm_create_run(
    summary: str = typer.Argument(..., help="运行标题"),
    plan_id: int = typer.Option(..., "--plan", "-p", help="测试计划 ID"),
    build_id: int = typer.Option(..., "--build", "-b", help="构建 ID"),
    notes: str = typer.Option("", "--notes", help="备注"),
) -> None:
    """创建测试运行。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        run = tm.create_run(
            summary=summary,
            plan_id=plan_id,
            build_id=build_id,
            notes=notes,
        )
    except Exception as e:
        console.print(f"[red]❌ 创建测试运行失败: {e}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]✅ 测试运行创建成功[/green]")
    console.print(f"   ID: {run.id}")
    console.print(f"   标题: {run.summary}")


@testm_app.command("import-pytest")
def testm_import_pytest(
    run_id: int = typer.Option(..., "--run", "-r", help="测试运行 ID"),
    report: str = typer.Option(..., "--report", "-f", help="pytest-json-report JSON 文件路径"),
    create_cases: bool = typer.Option(False, "--create-cases", help="自动创建缺失的用例"),
    product_id: int = typer.Option(0, "--product", "-p", help="产品 ID（自动创建时需要）"),
    category_id: int = typer.Option(0, "--category", "-c", help="分类 ID"),
    auto_bugs: bool = typer.Option(False, "--auto-bugs", help="失败用例自动建 Jira Bug"),
    upload_report: bool = typer.Option(False, "--upload", help="上传报告到 Confluence"),
) -> None:
    """导入 pytest 测试结果并处理（可选自动建 Bug + 上传报告）。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        result = tm.import_pytest_and_process(
            run_id=run_id,
            report_path=report,
            create_missing_cases=create_cases,
            product_id=product_id,
            category_id=category_id,
            auto_create_bugs=auto_bugs if auto_bugs else None,
            upload_report=upload_report,
        )
    except Exception as e:
        console.print(f"[red]❌ 导入失败: {e}[/red]")
        raise typer.Exit(1)

    imp = result["import_result"]
    console.print(f"[green]✅ 导入完成[/green]")
    console.print(f"   总数: {imp['total']} | 通过: {imp['passed']} | 失败: {imp['failed']} | "
                  f"跳过: {imp['skipped']}")
    console.print(f"   更新执行: {imp['updated_executions']}")
    if imp.get("created_cases"):
        console.print(f"   新建用例: {imp['created_cases']}")
    if result.get("bugs_created"):
        console.print(f"   创建 Bug: {result['bugs_created']}")
    if result.get("report_url"):
        console.print(f"   报告地址: {result['report_url']}")


@testm_app.command("report")
def testm_report(
    run_id: int = typer.Option(..., "--run", "-r", help="测试运行 ID"),
    output: str = typer.Option("", "--output", "-o", help="输出 HTML 文件路径（不上传时）"),
    upload: bool = typer.Option(False, "--upload", help="上传到 Confluence"),
) -> None:
    """生成测试运行报告。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    try:
        tm = get_test_manager()
        run = tm.get_run(run_id)
        if not run:
            console.print(f"[red]❌ 测试运行不存在: {run_id}[/red]")
            raise typer.Exit(1)

        executions = tm.list_executions(run_id)

        if upload:
            url = tm.report_sync.upload_run_report(run, executions)
            console.print(f"[green]✅ 报告已上传[/green]")
            console.print(f"   URL: {url}")
        else:
            html = tm.report_sync.generate_run_report(run, executions)
            out_path = output or f"test_report_{run_id}.html"
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(html)
            console.print(f"[green]✅ 报告已生成[/green]")
            console.print(f"   文件: {out_path}")
    except Exception as e:
        console.print(f"[red]❌ 生成报告失败: {e}[/red]")
        raise typer.Exit(1)


@testm_app.command("status")
def testm_status() -> None:
    """检查测试管理服务连接状态。"""
    setup_logging("INFO")
    from .test_management import get_test_manager

    tm = get_test_manager()
    console.print(f"[cyan]测试管理配置:[/cyan]")
    console.print(f"   启用: {tm.enabled}")
    console.print(f"   Provider: {tm.provider}")

    try:
        products = tm.list_products()
        console.print(f"   [green]连接正常[/green]，产品数: {len(products)}")
    except Exception as e:
        console.print(f"   [red]连接失败: {e}[/red]")

    # Bug 集成状态
    console.print()
    console.print(f"[cyan]Bug 集成:[/cyan]")
    try:
        bi = tm.bug_integration
        if bi._use_zentao:
            console.print(f"   [green]✓[/green] 禅道 Bug: 已启用")
        elif bi._jira:
            console.print(f"   [green]✓[/green] Jira Bug: 已配置")
        else:
            console.print(f"   [yellow]✗[/yellow] Bug 集成: 未配置")
    except Exception as e:
        console.print(f"   [red]Bug 集成检查失败: {e}[/red]")

    # 报告同步状态
    console.print()
    console.print(f"[cyan]报告同步:[/cyan]")
    try:
        rs = tm.report_sync
        if rs._use_zentao:
            console.print(f"   [green]✓[/green] 禅道报告: 已启用")
        elif rs._enabled:
            console.print(f"   [green]✓[/green] Confluence 报告: 已启用")
        else:
            console.print(f"   [yellow]✗[/yellow] 报告同步: 未启用")
    except Exception as e:
        console.print(f"   [red]报告同步检查失败: {e}[/red]")


# ============================================================
#  workflow —— 端到端工作流子命令
# ============================================================

workflow_app = typer.Typer(
    name="workflow",
    help="端到端 AI 工程工作流（需求→文档→Jira→测试→报告）",
    add_completion=False,
)
app.add_typer(workflow_app, name="workflow")


@workflow_app.command("start")
def workflow_start(
    prompt: str = typer.Argument(..., help="需求描述"),
    title: str = typer.Option("", "--title", "-t", help="需求标题"),
    user: str = typer.Option("", "--user", "-u", help="提出人"),
    auto_approve: bool = typer.Option(False, "--auto-approve", help="自动通过所有 HITL 节点（全自动模式）"),
    skip_hitl: bool = typer.Option(False, "--skip-hitl", help="跳过所有人工确认节点"),
    dry_run: bool = typer.Option(False, "--dry-run", help="只拆解不创建 Jira/Kiwi"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细日志"),
) -> None:
    """启动端到端 AI 工程工作流。

    流程：需求文档 → Confluence → 向量化 → 任务拆解 → Jira → 测试用例 → Kiwi → 测试报告 → Confluence
    """
    setup_logging("DEBUG" if verbose else "INFO")

    from .workflow.engine import HITLCheckpoint, WorkflowEngine, WorkflowPaused

    console.print()
    console.print("[bold cyan]🚀 云萱 AI 工程平台 —— 端到端工作流[/bold cyan]")
    console.print("=" * 60)
    console.print(f"📝 需求: {title or prompt[:80]}")
    console.print(f"👤 用户: {user or '未知'}")
    console.print(f"🤖 模式: {'全自动' if auto_approve or skip_hitl else '人机协同 (HITL)'}")
    console.print("=" * 60)
    console.print()

    # 构建引擎
    hitl_checkpoints = None  # 默认全部启用
    if skip_hitl:
        hitl_checkpoints = []
    elif auto_approve:
        hitl_checkpoints = []  # 全自动 = 跳过 HITL

    engine = WorkflowEngine(hitl_checkpoints=hitl_checkpoints, auto_approve=auto_approve)

    # 启动工作流
    try:
        ctx = engine.start(prompt, title=title, user=user)
    except WorkflowPaused as pause:
        # 第一个阶段后就暂停了 —— 显示当前状态
        # 需要从异常中恢复上下文 —— 这里简单处理，显示完成的阶段
        console.print("[yellow]⏸ 工作流已暂停等待确认[/yellow]")
        return

    # 显示结果
    _print_workflow_summary(ctx)


@workflow_app.command("decompose")
def workflow_decompose(
    prompt: str = typer.Argument(..., help="需求描述"),
    title: str = typer.Option("", "--title", "-t", help="需求标题"),
    output_json: bool = typer.Option(False, "--json", help="输出 JSON 格式"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细日志"),
) -> None:
    """仅做任务拆解（不创建 Jira）。"""
    setup_logging("DEBUG" if verbose else "INFO")

    from .workflow.task_decomposer import TaskDecomposer

    console.print(f"[cyan]📋 任务拆解: {title or prompt[:60]}[/cyan]")

    decomposer = TaskDecomposer(use_llm=True)
    result = decomposer.decompose(prompt, title=title)

    if output_json:
        import json as _json
        console.print(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        report = decomposer.dry_run_report(result)
        console.print(report)


@workflow_app.command("doc")
def workflow_doc(
    prompt: str = typer.Argument(..., help="需求描述"),
    title: str = typer.Option("", "--title", "-t", help="文档标题"),
    user: str = typer.Option("", "--user", "-u", help="提出人"),
    vectorize: bool = typer.Option(True, "--vectorize/--no-vectorize", help="是否向量化"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细日志"),
) -> None:
    """生成需求文档并写入 Confluence（可选向量化）。"""
    setup_logging("DEBUG" if verbose else "INFO")

    from .context.document_manager import get_document_manager

    console.print(f"[cyan]📝 生成需求文档: {title or prompt[:60]}[/cyan]")

    try:
        dm = get_document_manager()
        result = dm.create_and_vectorize_requirement(
            prompt,
            title=title,
            user=user,
            tags=["requirement"],
        )
        console.print()
        console.print(f"[green]✅ 文档创建成功[/green]")
        console.print(f"   标题: {result['title']}")
        console.print(f"   URL: {result['url']}")
        if vectorize:
            console.print(f"   向量化: {result['chunks_count']} 个 chunks")
    except Exception as e:
        console.print(f"[red]❌ 失败: {e}[/red]")
        raise typer.Exit(1)


@workflow_app.command("status")
def workflow_status() -> None:
    """检查工作流各组件连接状态。"""
    setup_logging("INFO")

    console.print("[cyan]🔍 工作流组件状态检查[/cyan]")
    console.print()

    # Confluence
    try:
        from .context.document_manager import get_document_manager
        dm = get_document_manager()
        if dm.confluence_enabled:
            console.print(f"   [green]✓[/green] Confluence: 已配置 ({dm._space_key})")
        else:
            console.print(f"   [yellow]✗[/yellow] Confluence: 未配置")
    except Exception as e:
        console.print(f"   [red]✗[/red] Confluence: {e}")

    # Jira
    try:
        from .workflow.task_decomposer import get_task_decomposer
        td = get_task_decomposer()
        if td.jira_enabled:
            console.print(f"   [green]✓[/green] Jira: 已配置 ({td._project_key})")
        else:
            console.print(f"   [yellow]✗[/yellow] Jira: 未配置")
    except Exception as e:
        console.print(f"   [red]✗[/red] Jira: {e}")

    # 禅道 (ZenTao) — 可同时替代 Jira + Confluence
    try:
        from app.config import get_settings
        zentao_cfg = get_settings().integrations.zentao
        if zentao_cfg.enabled:
            from .workflow.task_decomposer import get_task_decomposer
            from .context.document_manager import get_document_manager
            td = get_task_decomposer()
            dm = get_document_manager()
            task_ok = "✓" if td.zentao_enabled else "✗"
            doc_ok = "✓" if dm.zentao_enabled else "✗"
            product_info = zentao_cfg.default_product or "未指定默认产品"
            console.print(f"   [green]✓[/green] 禅道: 已启用 (产品: {product_info})")
            console.print(f"      任务: [{task_ok}]  文档: [{doc_ok}]  Bug: [✓]")
        else:
            console.print(f"   [dim]○[/dim] 禅道: 未启用 (默认使用 Jira + Confluence)")
    except Exception as e:
        console.print(f"   [red]✗[/red] 禅道: {e}")

    # Kiwi TCMS
    try:
        from .test_management import get_test_manager
        tm = get_test_manager()
        if tm.enabled:
            products = tm.list_products()
            console.print(f"   [green]✓[/green] Kiwi TCMS: 连接正常 ({len(products)} 个产品)")
        else:
            console.print(f"   [yellow]✗[/yellow] Kiwi TCMS: 未启用")
    except Exception as e:
        console.print(f"   [red]✗[/red] Kiwi TCMS: {e}")

    # Qdrant
    try:
        from .context.store import get_context_store
        store = get_context_store()
        count = store.count()
        console.print(f"   [green]✓[/green] Qdrant: 已连接 ({count} 个向量)")
    except Exception as e:
        console.print(f"   [red]✗[/red] Qdrant: {e}")


def _print_workflow_summary(ctx) -> None:
    """打印工作流摘要。"""
    console.print()
    console.print("=" * 60)
    if ctx.current_phase.value == "completed":
        console.print(f"✅ [green]工作流完成[/green] — {ctx.title}")
    else:
        console.print(f"⏹ [yellow]工作流暂停[/yellow] — 阶段: {ctx.current_phase.value}")
    console.print(f"🆔 工作流 ID: {ctx.workflow_id}")
    console.print("=" * 60)

    # 各阶段产出
    table = Table(title="阶段产出")
    table.add_column("阶段", style="cyan")
    table.add_column("状态", style="green")
    table.add_column("详情", style="white")

    # 需求文档
    if ctx.confluence_page:
        page = ctx.confluence_page
        table.add_row(
            "需求文档",
            "✅ 完成",
            page.get("url") or "本地文档",
        )

    # 向量化
    if ctx.chunks_count > 0:
        table.add_row(
            "RAG 向量化",
            "✅ 完成",
            f"{ctx.chunks_count} 个 chunks",
        )

    # 任务拆解
    dec = ctx.decomposition
    if dec:
        table.add_row(
            "任务拆解",
            "✅ 完成",
            f"{len(dec.get('stories', []))} 个 Story",
        )

    # Jira
    if ctx.jira_result:
        jr = ctx.jira_result
        table.add_row(
            "Jira 创建",
            "✅ 完成" if jr.get("total_stories", 0) > 0 else "⚠ 未创建",
            f"{jr.get('total_stories', 0)} Story / {jr.get('total_subtasks', 0)} Sub-task",
        )

    # 测试用例
    if ctx.kiwi_result:
        kr = ctx.kiwi_result
        table.add_row(
            "测试用例",
            "✅ 完成",
            f"{kr.get('count', 0)} 个用例",
        )

    # 报告
    if ctx.test_report:
        tr = ctx.test_report
        table.add_row(
            "测试报告",
            "✅ 完成" if tr.get("success") else "⚠ 失败",
            tr.get("url") or "未上传",
        )

    console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
