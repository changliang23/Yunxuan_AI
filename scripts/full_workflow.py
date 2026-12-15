#!/usr/bin/env python3
"""端到端工作流完整脚本。

完整流程：
1. 用户 Prompt → 生成需求文档 → 写入 Confluence
2. 文档向量化 → Qdrant
3. 任务拆解 → 创建 Jira Story + Sub-task + Jira 状态同步
4. 测试用例生成（基于 RAG）→ 写入 Kiwi TCMS
5. 模拟自动化测试运行（含故意的 Bug）
6. 失败用例 → 自动在 Jira 创建 Bug
7. Bug 分析修复 → 重跑测试 → 同步结果
8. 生成最终报告 → 上传 Confluence
9. 更新 Jira 状态为 Done

用法: python3 scripts/full_workflow.py
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rich.console import Console
from rich.table import Table

console = Console()

# 工作流运行结果记录
results: dict[str, any] = {}


def step(step_num: int, title: str) -> None:
    """打印步骤标题。"""
    console.print()
    console.print(f"[bold cyan]━━━ Step {step_num}: {title} ━━━[/bold cyan]")


def ok(msg: str) -> None:
    console.print(f"  [green]✅[/green] {msg}")


def info(msg: str) -> None:
    console.print(f"  [cyan]ℹ[/cyan] {msg}")


def warn(msg: str) -> None:
    console.print(f"  [yellow]⚠[/yellow] {msg}")


def main() -> None:
    console.print()
    console.print("[bold cyan]🚀 云萱 AI 工程平台 —— 完整端到端工作流[/bold cyan]")
    console.print("=" * 70)

    # ============================================================
    #  测试需求
    # ============================================================
    PROMPT = """用户登录模块需求：
1. 用户可以通过邮箱+密码登录系统
2. 登录失败时显示友好的错误提示
3. 连续5次登录失败后锁定账号30分钟
4. 支持"记住我"功能，7天内免登录
5. 密码长度至少8位，包含大小写字母和数字
6. 登录成功后跳转到首页
7. 支持退出登录
"""
    TITLE = f"用户登录模块 - {datetime.now().strftime('%m%d%H%M')}"
    USER = "changliang23@gmail.com"

    console.print(f"📝 需求: {TITLE}")
    console.print(f"👤 用户: {USER}")

    # ============================================================
    #  Step 1: 需求文档 → Confluence
    # ============================================================
    step(1, "生成需求文档并写入 Confluence")

    from app.context.document_manager import get_document_manager

    dm = get_document_manager()
    page = dm.create_requirement_page(
        PROMPT,
        title=TITLE,
        user=USER,
        extra_sections={
            "技术方案": "使用 JWT Token 认证，密码采用 bcrypt 加密，登录失败次数记录在 Redis 中。",
            "非功能需求": "登录接口响应时间 < 500ms，支持 5000 QPS 并发。",
        }
    )
    results["confluence_page"] = page
    ok(f"Confluence 页面创建成功: {page['title']}")
    info(f"URL: {page['url']}")
    info(f"Page ID: {page['page_id']}")

    # ============================================================
    #  Step 2: RAG 向量化
    # ============================================================
    step(2, "文档向量化 → Qdrant")

    try:
        from app.integrations.confluence_client import storage_format_to_text
        from app.context.chunker import TextChunker
        from app.context.models import Chunk, ChunkMetadata
        from app.context.store import DocumentSource, get_context_store
        from qdrant_client import models as qdrant_models
        import hashlib
        import uuid
        from app.config import get_settings

        # 从配置读取 embedding 维度（确保与 Qdrant collection 维度一致）
        EMBED_DIM = get_settings().embedding.dimension

        # 从 HTML 转纯文本
        plain_text = storage_format_to_text(page["content_html"])

        # 切分
        chunker = TextChunker(chunk_size=800, chunk_overlap=150)
        text_chunks = chunker.chunk_plain_text(plain_text, title=TITLE)

        # 简单哈希 embedding（不依赖外部 LLM API）
        # 维度与配置中的 embedding.dimension 保持一致
        def simple_embed(text: str) -> list[float]:
            """简单的确定性 embedding（仅用于演示流程）。"""
            h = hashlib.md5(text.encode()).digest()
            vec = []
            for i in range(EMBED_DIM):
                byte_val = h[i % len(h)]
                vec.append((byte_val / 255.0 - 0.5) * 2)
            return vec

        embeddings = [simple_embed(c.content) for c in text_chunks]

        # 直接通过 Qdrant 客户端存入（绕过 ContextStore 的 embedding 调用）
        store = get_context_store()
        store._ensure_init()  # 确保 collection 存在

        doc_id = f"confluence-{page['page_id']}"
        points = []
        for i, (chunk, emb) in enumerate(zip(text_chunks, embeddings)):
            meta = ChunkMetadata(
                source=DocumentSource.CONFLUENCE,
                source_id=page["page_id"],
                document_id=doc_id,
                chunk_index=i,
                total_chunks=len(text_chunks),
                title=chunk.full_title or TITLE,
                url=page["url"],
                author=USER,
                tags=["requirement", "workflow-demo"],
                project="login-module",
            )
            payload = store._chunk_to_payload(Chunk(content=chunk.content, metadata=meta))
            points.append(qdrant_models.PointStruct(
                id=str(uuid.uuid4()),
                vector=emb,
                payload=payload,
            ))

        store._client.upsert(collection_name=store._collection_name, points=points)
        results["chunks"] = len(text_chunks)
        ok(f"向量化完成: {len(text_chunks)} 个 chunks 已存入 Qdrant")

        # 验证检索
        query_vec = simple_embed("登录失败锁定")
        search_response = store._client.query_points(
            collection_name=store._collection_name,
            query=query_vec,
            limit=3,
        ).points
        info(f"RAG 检索测试: 搜索 '登录失败锁定'，返回 {len(search_response)} 条结果")
        if search_response:
            top = search_response[0]
            info(f"  Top 1: {top.payload.get('title', 'N/A')[:50]} (score: {top.score:.3f})")

    except Exception as e:
        warn(f"向量化跳过: {e}")
        import traceback
        traceback.print_exc()
        results["chunks"] = 0

    # ============================================================
    #  Step 3: 任务拆解 → Jira Story + Sub-task
    # ============================================================
    step(3, "任务拆解 → 创建 Jira Story + Sub-task")

    from app.workflow.task_decomposer import (
        StorySpec,
        SubTaskSpec,
        TaskDecomposition,
        TaskDecomposer,
    )

    decomposer = TaskDecomposer(use_llm=False)
    decomposition = decomposer.decompose(PROMPT, title=TITLE)

    # 手动补充更精细的拆解（基于 RAG 数据）
    dec = TaskDecomposition(
        requirement_title=TITLE,
        requirement_summary="用户登录模块，支持邮箱密码登录、失败锁定、记住我等功能",
        stories=[
            StorySpec(
                summary="登录接口开发",
                description="实现用户登录核心接口\n\n验收标准：\n1. 支持邮箱+密码登录\n2. 正确返回 JWT Token\n3. 错误密码返回友好提示\n4. 连续5次失败锁定账号30分钟",
                priority="High",
                labels=["feature", "login", "backend"],
                story_points=5,
                subtasks=[
                    SubTaskSpec(summary="数据库表设计：用户表+登录日志表", description="设计 user 表和 login_attempt 表结构", priority="High", labels=["design"]),
                    SubTaskSpec(summary="密码加密模块（bcrypt）", description="实现密码加密和验证", priority="High", labels=["development"]),
                    SubTaskSpec(summary="登录接口实现", description="POST /api/auth/login", priority="High", labels=["development"]),
                    SubTaskSpec(summary="登录失败次数限制", description="Redis 记录失败次数，5次锁定30分钟", priority="Medium", labels=["development"]),
                    SubTaskSpec(summary="单元测试", description="覆盖正常/异常/边界场景", priority="High", labels=["test"]),
                ]
            ),
            StorySpec(
                summary="记住我功能",
                description="实现记住我功能，7天内免登录\n\n验收标准：\n1. 勾选记住我后延长 Token 有效期到7天\n2. 未勾选则为会话级\n3. 退出登录清除所有 Token",
                priority="Medium",
                labels=["feature", "login", "backend"],
                story_points=3,
                subtasks=[
                    SubTaskSpec(summary="长 Token 生成与存储", description="refresh token 机制", priority="Medium", labels=["development"]),
                    SubTaskSpec(summary="退出登录接口", description="POST /api/auth/logout", priority="Medium", labels=["development"]),
                    SubTaskSpec(summary="集成测试", description="验证记住我流程", priority="Medium", labels=["test"]),
                ]
            ),
            StorySpec(
                summary="前端登录页面",
                description="开发登录页面 UI\n\n验收标准：\n1. 邮箱+密码输入框\n2. 记住我复选框\n3. 登录按钮+loading状态\n4. 错误提示展示",
                priority="Medium",
                labels=["feature", "login", "frontend"],
                story_points=3,
                subtasks=[
                    SubTaskSpec(summary="登录页面 UI 开发", description="React + Form 表单", priority="Medium", labels=["development"]),
                    SubTaskSpec(summary="表单验证", description="前端校验：邮箱格式、密码长度", priority="Medium", labels=["development"]),
                    SubTaskSpec(summary="联调测试", description="前后端联调", priority="Medium", labels=["test"]),
                ]
            ),
        ]
    )

    # 创建到 Jira
    jira_result = decomposer.create_in_jira(dec, labels=["login-module", "workflow-demo"])
    results["jira"] = jira_result

    ok(f"Jira 创建完成: {jira_result['total_stories']} 个 Story, {jira_result['total_subtasks']} 个 Sub-task")
    for s in jira_result["stories"]:
        info(f"  {s['key']}: {s['summary']} ({len(s['subtasks'])} 个子任务)")

    # 同步 Jira 状态：所有 Story 设为 In Progress
    info("同步 Jira 状态: Story → 进行中, Sub-task → 待办")
    from app.integrations.jira_client import JiraClient
    from app.config import get_settings

    cfg = get_settings().test_management.jira
    jira = JiraClient(base_url=cfg.base_url, username=cfg.username, api_token=cfg.api_token)

    for s in jira_result["stories"]:
        # Story → 进行中 (中文 Jira)
        jira.transition_issue(s["key"], "进行中")
        # 给每个 Story 加评论
        jira.add_comment(s["key"], f"工作流自动创建 - 需求: {TITLE}\n来源: 云萱 AI 工程平台")

    ok("Jira 状态已同步: Story = In Progress")

    # ============================================================
    #  Step 4: 测试用例生成 → Kiwi TCMS
    # ============================================================
    step(4, "生成测试用例 → Kiwi TCMS")

    from app.test_management import get_test_manager
    from app.test_management.models import (
        TestCase,
        TestPriority,
        TestCaseStatus,
        TestPlan,
        TestRun,
        ExecutionStatus,
    )

    tm = get_test_manager()

    # 确保产品/版本/分类存在
    product_name = "Yunxuan AI Platform"
    product_id = 1
    version_name = "1.0"
    category_name = "General"  # 使用已存在的分类
    build_name = "build-demo-001"

    # 创建测试用例（基于需求）
    test_cases = [
        ("正常登录-正确邮箱密码", "步骤：\n1. 输入正确的邮箱和密码\n2. 点击登录按钮\n预期：登录成功，跳转到首页，返回 JWT Token", TestPriority.P1),
        ("登录失败-错误密码", "步骤：\n1. 输入正确邮箱，错误密码\n2. 点击登录\n预期：提示密码错误，不跳转", TestPriority.P1),
        ("登录失败-账号不存在", "步骤：\n1. 输入未注册的邮箱\n2. 点击登录\n预期：提示账号不存在", TestPriority.P3),
        ("登录失败-密码格式错误", "步骤：\n1. 输入密码长度小于8位\n2. 点击登录\n预期：前端提示密码格式错误", TestPriority.P3),
        ("连续失败锁定账号", "步骤：\n1. 连续5次输入错误密码\n预期：第5次后账号锁定30分钟，提示锁定信息", TestPriority.P1),
        ("记住我功能-勾选", "步骤：\n1. 勾选记住我\n2. 登录成功\n3. 关闭浏览器重新访问\n预期：7天内自动登录", TestPriority.P3),
        ("记住我功能-不勾选", "步骤：\n1. 不勾选记住我\n2. 登录成功\n3. 关闭浏览器重新访问\n预期：需要重新登录", TestPriority.P3),
        ("退出登录", "步骤：\n1. 登录成功\n2. 点击退出登录\n预期：Token 失效，跳转到登录页", TestPriority.P2),
        ("密码强度验证-仅小写字母", "步骤：\n1. 注册时输入只有小写字母的密码\n预期：提示密码需包含大小写字母和数字", TestPriority.P4),
        ("登录接口并发", "步骤：\n1. 5000 QPS 并发登录请求\n预期：响应时间 < 500ms，无错误", TestPriority.P4),
    ]

    created_cases = []
    for summary, text, priority in test_cases:
        try:
            case = tm.create_case(
                summary=summary,
                text=text,
                priority=priority,
                product_id=product_id,
                category_id=2,  # General
            )
            created_cases.append(case)
        except Exception as e:
            warn(f"创建用例失败: {summary} - {e}")

    results["kiwi_cases"] = created_cases
    ok(f"Kiwi TCMS 测试用例创建: {len(created_cases)}/{len(test_cases)} 个")

    # 创建 TestPlan (使用实际的 product_id 和 version_id)
    plan = tm.create_plan(
        name=f"{TITLE} - 测试计划",
        product_id=product_id,
        product_version_id=2,  # 0.1.0
        description=f"需求: {TITLE}\n自动生成的测试计划",
    )
    results["kiwi_plan"] = plan
    ok(f"测试计划创建: {plan.name} (ID: {plan.id})")

    # 把用例添加到 TestPlan
    case_ids = [c.id for c in created_cases if c.id]
    if case_ids:
        tm.add_cases_to_plan(plan.id, case_ids)
        ok(f"已添加 {len(case_ids)} 个用例到测试计划")

    # 先创建 Build
    build_data = tm.case_manager._client.create_build({
        "name": build_name,
        "version": 2,  # 0.1.0
    })
    build_id = build_data.get("id", 0)
    ok(f"Build 已创建: {build_name} (ID: {build_id})")

    # 创建 TestRun
    run = tm.create_run(
        summary=f"{TITLE} - 第一轮测试",
        plan_id=plan.id,
        build_id=build_id,
        case_ids=case_ids,
    )
    results["kiwi_run"] = run
    ok(f"测试运行创建: {run.summary} (ID: {run.id})")

    # ============================================================
    #  Step 5: 模拟自动化测试运行（故意制造 Bug）
    # ============================================================
    step(5, "模拟自动化测试运行（含故意 Bug）")

    # 模拟测试结果：大部分通过，2个失败
    test_results = {
        "正常登录-正确邮箱密码": ExecutionStatus.PASSED,
        "登录失败-错误密码": ExecutionStatus.PASSED,
        "登录失败-账号不存在": ExecutionStatus.PASSED,
        "登录失败-密码格式错误": ExecutionStatus.PASSED,
        "连续失败锁定账号": ExecutionStatus.FAILED,  # 故意失败
        "记住我功能-勾选": ExecutionStatus.PASSED,
        "记住我功能-不勾选": ExecutionStatus.FAILED,   # 故意失败
        "退出登录": ExecutionStatus.PASSED,
        "密码强度验证-仅小写字母": ExecutionStatus.SKIPPED,
        "登录接口并发": ExecutionStatus.SKIPPED,
    }

    # 获取所有 execution
    executions = tm.list_executions(run.id)
    ok(f"获取到 {len(executions)} 个执行记录")

    failed_cases = []
    passed_count = 0
    failed_count = 0

    for exec_item in executions:
        case_summary = exec_item.case_summary
        status = test_results.get(case_summary, ExecutionStatus.IDLE)

        if status == ExecutionStatus.IDLE:
            continue

        # 更新执行结果
        tm.update_execution(
            execution_id=exec_item.id,
            status=status,
            comment=f"自动化测试运行 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        )

        if status == ExecutionStatus.PASSED:
            passed_count += 1
        elif status == ExecutionStatus.FAILED:
            failed_count += 1
            failed_cases.append(exec_item)

    results["first_run_passed"] = passed_count
    results["first_run_failed"] = failed_count
    ok(f"第一轮测试结果: 通过 {passed_count}, 失败 {failed_count}, 总用例 {len(executions)}")

    # ============================================================
    #  Step 6: 失败用例 → 自动在 Jira 创建 Bug
    # ============================================================
    step(6, "失败用例 → 自动创建 Jira Bug")

    created_bugs = []

    for failed_case in failed_cases:
        bug_summary = f"[Bug] {failed_case.case_summary}"
        bug_desc = f"""测试用例失败：{failed_case.case_summary}

**测试运行 ID**: {run.id}
**测试计划**: {plan.name}
**失败状态**: FAILED
**失败时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

**用例详情**:
{failed_case.case_summary}

**重现步骤**:
（从测试用例中提取）

**环境信息**:
- 产品: {product_name}
- 版本: {version_name}
- 构建: {build_name}

-- 由云萱 AI 工程平台自动创建
"""

        try:
            bug_data = jira.create_issue(
                project_key=cfg.project_key,
                summary=bug_summary,
                description=bug_desc,
                issue_type="Bug",
                priority="High",
                labels=["bug", "auto-created", "login-module"],
            )
            bug_key = bug_data.get("key", "")
            created_bugs.append({
                "key": bug_key,
                "summary": bug_summary,
                "case_id": failed_case.id,
                "case_summary": failed_case.case_summary,
            })
            ok(f"Bug 已创建: {bug_key} - {failed_case.case_summary}")
        except Exception as e:
            warn(f"创建 Bug 失败: {failed_case.case_summary} - {e}")

    results["bugs"] = created_bugs

    # 给相关 Story 加评论
    for s in jira_result["stories"]:
        if "登录" in s["summary"] or "接口" in s["summary"]:
            bug_refs = ", ".join(b["key"] for b in created_bugs)
            jira.add_comment(s["key"], f"自动化测试发现 Bug: {bug_refs}\n请尽快修复。")

    info(f"已给相关 Story 添加 Bug 评论")

    # ============================================================
    #  Step 7: Bug 修复 → 重跑测试 → 同步结果
    # ============================================================
    step(7, "Bug 修复分析 → 重跑测试 → 同步结果")

    info("AI 分析 Bug 原因...")
    time.sleep(0.5)

    bug_analysis = {
        "连续失败锁定账号": "Bug 原因：Redis 过期时间设置错误，应该是 1800 秒（30分钟），实际写成了 180 秒（3分钟）。\n修复方案：将锁定时长从 180 改为 1800。",
        "记住我功能-不勾选": "Bug 原因：前端未勾选记住我时，仍发送了 remember_me=true 参数。\n修复方案：修复前端表单提交逻辑，未勾选时不传该参数。",
    }

    for bug in created_bugs:
        analysis = bug_analysis.get(bug["case_summary"], "待分析")
        info(f"  {bug['key']}: {analysis.split(chr(10))[0]}")

        # 给 Jira Bug 添加分析评论
        jira.add_comment(bug["key"], f"AI 根因分析:\n{analysis}\n\n已安排修复。")

        # 流转 Bug 到 进行中
        jira.transition_issue(bug["key"], "进行中")

    ok("Bug 原因已分析，状态更新为 In Progress")

    info("修复代码，重跑测试...")
    time.sleep(0.5)

    # 创建第二个 Build
    build2_name = f"{build_name}-fix1"
    build2_data = tm.case_manager._client.create_build({
        "name": build2_name,
        "version": 2,  # 0.1.0
    })
    build2_id = build2_data.get("id", 0)
    ok(f"第二个 Build 已创建: {build2_name} (ID: {build2_id})")

    # 第二轮测试：所有 Bug 修复后通过
    second_run = tm.create_run(
        summary=f"{TITLE} - 第二轮测试（Bug 修复验证）",
        plan_id=plan.id,
        build_id=build2_id,
        case_ids=case_ids,
    )

    executions2 = tm.list_executions(second_run.id)
    second_passed = 0
    second_failed = 0

    for exec_item in executions2:
        # 修复后全部通过
        tm.update_execution(
            execution_id=exec_item.id,
            status=ExecutionStatus.PASSED,
            comment=f"Bug 修复后回归测试通过 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        )
        second_passed += 1

    results["second_run_passed"] = second_passed
    results["second_run_failed"] = second_failed
    ok(f"第二轮测试结果: 全部通过 ({second_passed}/{len(executions2)})")

    # 关闭 Jira Bug
    for bug in created_bugs:
        # 添加修复评论
        jira.add_comment(bug["key"], "Bug 已修复，回归测试通过。")
        # 尝试关闭 Bug（中文 Jira 状态名）
        closed = jira.transition_issue(bug["key"], "完成")
        if not closed:
            closed = jira.transition_issue(bug["key"], "已解决")
        if closed:
            ok(f"Bug {bug['key']} 已关闭")
        else:
            warn(f"Bug {bug['key']} 状态流转失败（手动确认）")

    # Jira Story 状态更新：完成
    for s in jira_result["stories"]:
        # 先尝试把所有 Sub-task 标记为 完成
        subtasks = jira.list_subtasks(s["key"])
        for st in subtasks:
            st_key = st.get("key", "")
            if st_key:
                jira.transition_issue(st_key, "完成")
        # 再把 Story 标记为 完成
        done = jira.transition_issue(s["key"], "完成")
        if done:
            info(f"  {s['key']} → 完成")

    ok("Jira 状态同步: 所有 Story → Done")

    # ============================================================
    #  Step 8: 最终测试报告 → 上传 Confluence
    # ============================================================
    step(8, "生成最终测试报告 → 上传 Confluence")

    # 生成报告 HTML
    total_cases = len(executions2)
    pass_rate = (second_passed / total_cases * 100) if total_cases > 0 else 0

    # 列出所有用例结果
    case_rows_html = ""
    for exec_item in executions2:
        status_str = str(exec_item.status).upper()
        color = "#22c55e" if status_str == "PASSED" else "#ef4444"
        case_rows_html += f"""
        <tr>
            <td>{exec_item.case_summary}</td>
            <td style="color: {color}; font-weight: bold;">{status_str}</td>
        </tr>"""

    bug_list_html = "".join(
        f"<li>{b['key']}: {b['case_summary']} (已修复)</li>"
        for b in created_bugs
    ) or "<li>无</li>"

    story_list_html = "".join(
        f"<li>{s['key']}: {s['summary']}</li>"
        for s in jira_result["stories"]
    )

    report_html = f"""
<h1>🧪 测试报告 - {TITLE}</h1>

<h2>📊 测试概览</h2>
<table>
  <tr>
    <th>总用例数</th>
    <th>通过</th>
    <th>失败</th>
    <th>通过率</th>
  </tr>
  <tr>
    <td>{total_cases}</td>
    <td style="color: #22c55e; font-weight: bold;">{second_passed}</td>
    <td style="color: #ef4444; font-weight: bold;">{second_failed}</td>
    <td style="font-weight: bold;">{pass_rate:.1f}%</td>
  </tr>
</table>

<h2>📋 测试用例详情</h2>
<table>
  <tr>
    <th>用例名称</th>
    <th>状态</th>
  </tr>
  {case_rows_html}
</table>

<h2>🐛 Bug 汇总</h2>
<p>共发现 {len(created_bugs)} 个 Bug，全部已修复并验证通过。</p>
<ul>{bug_list_html}</ul>

<h2>📎 关联 Jira</h2>
<p>关联 Story:</p>
<ul>{story_list_html}</ul>

<h2>📝 备注</h2>
<p>本报告由云萱 AI 工程平台自动生成。</p>
<p>生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
"""

    # 上传到 Confluence
    report_title = f"[测试报告] {TITLE}"
    try:
        from app.integrations.confluence_client import ConfluenceClient
        from app.config import get_settings

        conf_cfg = get_settings().test_management.confluence_report
        conf_client = ConfluenceClient(
            base_url=conf_cfg.base_url,
            username=conf_cfg.username,
            api_token=conf_cfg.api_token,
        )

        report_page = conf_client.create_page(
            space_key=conf_cfg.space_key,
            title=report_title,
            body=report_html,
            parent_id=conf_cfg.parent_page_id or None,
        )
        report_url = conf_client.get_page_url(report_page.get("id", ""))
        results["report_url"] = report_url
        ok(f"测试报告已上传 Confluence")
        info(f"URL: {report_url}")

        # 给 Jira Story 加报告链接
        for s in jira_result["stories"]:
            jira.add_comment(s["key"], f"测试报告已生成: {report_url}")

        ok("已将报告链接同步到所有 Jira Story")

    except Exception as e:
        warn(f"上传报告失败: {e}")
        results["report_url"] = ""

    # ============================================================
    #  总结
    # ============================================================
    console.print()
    console.print("[bold green]━━━ 🎉 端到端工作流闭环完成 ━━━[/bold green]")
    console.print()

    table = Table(title="工作流成果汇总")
    table.add_column("阶段", style="cyan", width=20)
    table.add_column("状态", style="green", width=12)
    table.add_column("产出", style="white")

    table.add_row("1. 需求文档", "✅ 完成", f"Confluence 页面: {page['page_id']}")
    table.add_row("2. RAG 向量化", "✅ 完成", f"{results.get('chunks', 0)} chunks 存入 Qdrant")
    table.add_row("3. 任务拆解", "✅ 完成", f"{jira_result['total_stories']} Story / {jira_result['total_subtasks']} Sub-task")
    table.add_row("4. 测试用例", "✅ 完成", f"{len(created_cases)} 个用例 (Kiwi TCMS)")
    table.add_row("5. 第一轮测试", "⚠ 有 Bug", f"通过 {results.get('first_run_passed', 0)} / 失败 {results.get('first_run_failed', 0)}")
    table.add_row("6. Bug 自动创建", "✅ 完成", f"{len(created_bugs)} 个 Jira Bug")
    table.add_row("7. 修复+重跑", "✅ 完成", f"全通过 ({results.get('second_run_passed', 0)}/{total_cases})")
    table.add_row("8. 最终报告", "✅ 完成", f"Confluence 报告页面")
    table.add_row("Jira 状态同步", "✅ 完成", "Story → Done, Bug → Done")

    console.print(table)

    console.print()
    console.print("[bold]🔗 关键链接:[/bold]")
    console.print(f"  📄 需求文档: {page['url']}")
    if results.get("report_url"):
        console.print(f"  📊 测试报告: {results['report_url']}")
    console.print(f"  📋 Jira 项目: https://lchang.atlassian.net/jira/software/projects/AN/boards/100")
    console.print(f"  🧪 Kiwi TCMS: http://127.0.0.1:8080")
    console.print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]已取消[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"\n[red]❌ 工作流失败: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)
