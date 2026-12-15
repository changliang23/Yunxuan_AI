#!/usr/bin/env python3
"""禅道集成端到端测试脚本。

测试内容：
1. 文档管理：创建需求文档 → 禅道文档库
2. 任务拆解：拆解需求 → 禅道需求 + 任务
3. Bug 集成：创建 Bug → 禅道 Bug
4. 报告同步：上传测试报告 → 禅道文档库
"""

import sys
import os

# 临时启用禅道
os.environ["ZENTAO_ENABLED"] = "true"
os.environ["ZENTAO_BASE_URL"] = "http://localhost:8081"
os.environ["ZENTAO_USERNAME"] = "root"
os.environ["ZENTAO_PASSWORD"] = "Admin123456"
os.environ["ZENTAO_DEFAULT_PRODUCT"] = "3"   # ZentaoTest
os.environ["ZENTAO_DEFAULT_PROJECT"] = "10"  # ZentaoTest项目
os.environ["ZENTAO_DEFAULT_EXECUTION"] = "12"  # Sprint1

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.logging_config import get_logger, setup_logging
setup_logging("WARNING")  # 减少日志输出
logger = get_logger(__name__)


def test_document_manager():
    """测试 1: 文档管理 - 创建需求文档到禅道"""
    print("\n" + "=" * 60)
    print("测试 1: 文档管理 - 创建需求文档到禅道")
    print("=" * 60)

    from app.context.document_manager import DocumentManager
    dm = DocumentManager()

    assert dm.zentao_enabled, "禅道文档应已启用"
    print(f"  ✓ 禅道文档已启用")

    # 创建需求文档
    result = dm.create_requirement_in_zentao(
        "用户需要一个登录系统，支持手机号和邮箱两种登录方式。"
        "登录后可以查看个人信息、修改密码。",
        title="用户登录系统需求",
        user="tester",
        product_id=3,
    )

    assert result.get("doc_id"), f"文档ID应存在: {result}"
    assert result.get("url"), "文档URL应存在"
    print(f"  ✓ 文档创建成功: {result['title']}")
    print(f"    ID: {result['doc_id']}")
    print(f"    URL: {result['url']}")

    # 向量化（需要 LLM API key，此处仅做文档创建验证）
    # chunks = dm.vectorize_html(...)
    print(f"  ⊘ 向量化: 跳过（需配置 LLM embedding）")

    return result


def test_task_decomposer():
    """测试 2: 任务拆解 - 创建禅道需求 + 任务"""
    print("\n" + "=" * 60)
    print("测试 2: 任务拆解 - 创建禅道需求 + 任务")
    print("=" * 60)

    from app.workflow.task_decomposer import TaskDecomposer, TaskDecomposition, StorySpec, SubTaskSpec

    decomposer = TaskDecomposer(use_llm=False)

    assert decomposer.zentao_enabled, "禅道任务拆解应已启用"
    print(f"  ✓ 禅道任务拆解已启用")

    # 构造一个拆解结果
    dec = TaskDecomposition(
        requirement_title="用户登录系统",
        requirement_summary="实现用户登录功能",
    )

    story1 = StorySpec(
        summary="实现手机号登录功能",
        description="用户可以通过手机号+密码登录系统\n验收标准：输入正确的手机号和密码可登录成功",
        priority="High",
        labels=["feature", "auth"],
        story_points=5,
    )
    story1.subtasks.append(SubTaskSpec(
        summary="手机号登录接口开发",
        description="开发后端API接口",
        priority="High",
        labels=["devel"],
    ))
    story1.subtasks.append(SubTaskSpec(
        summary="手机号登录前端页面",
        description="开发前端登录页面",
        priority="Medium",
        labels=["ui"],
    ))
    story1.subtasks.append(SubTaskSpec(
        summary="登录功能单元测试",
        description="编写单元测试用例",
        priority="Medium",
        labels=["test"],
    ))

    story2 = StorySpec(
        summary="实现邮箱登录功能",
        description="用户可以通过邮箱+密码登录系统",
        priority="Medium",
        labels=["feature", "auth"],
        story_points=3,
    )
    story2.subtasks.append(SubTaskSpec(
        summary="邮箱登录接口开发",
        description="开发后端API",
        priority="Medium",
        labels=["devel"],
    ))

    dec.stories = [story1, story2]

    # 创建到禅道
    result = decomposer.create_in_zentao(
        dec,
        product_id=3,
        execution_id=12,
        keywords=["e2e-test"],
    )

    assert result.get("total_stories") == 2, f"应创建 2 个需求，实际 {result.get('total_stories')}"
    assert result.get("total_tasks") == 4, f"应创建 4 个任务，实际 {result.get('total_tasks')}"
    print(f"  ✓ 需求创建成功: {result['total_stories']} 个需求, {result['total_tasks']} 个任务")

    for s in result["stories"]:
        print(f"    - 需求 #{s['id']}: {s['title']} ({len(s['tasks'])} 个任务)")

    return result


def test_bug_integration():
    """测试 3: Bug 集成 - 创建禅道 Bug"""
    print("\n" + "=" * 60)
    print("测试 3: Bug 集成 - 创建禅道 Bug")
    print("=" * 60)

    from app.test_management.bug_integration import BugIntegration
    from app.test_management.models import TestExecution, ExecutionStatus

    bi = BugIntegration(use_zentao=True)

    assert bi._use_zentao, "禅道 Bug 集成都已启用"
    print(f"  ✓ 禅道 Bug 集成已启用")

    # 模拟一个失败的测试执行
    exec_data = TestExecution(
        id=999,
        case_id=1,
        run_id=1,
        case_summary="用户登录 - 错误密码测试",
        run_summary="E2E测试运行",
        status=ExecutionStatus.FAILED,
        duration_seconds=1.5,
        comments=["错误信息: AssertionError - 预期返回401，实际返回200"],
        bug_ids=[],
    )

    bug = bi.create_bug_from_failed_execution(exec_data)

    assert bug.external_id, f"Bug ID 应存在: {bug}"
    assert bug.source == "zentao", f"Bug source 应为 zentao，实际 {bug.source}"
    print(f"  ✓ Bug 创建成功: #{bug.external_id}")
    print(f"    标题: {bug.summary}")
    print(f"    URL: {bug.url}")

    return bug


def test_report_sync():
    """测试 4: 报告同步 - 上传测试报告到禅道"""
    print("\n" + "=" * 60)
    print("测试 4: 报告同步 - 上传测试报告到禅道")
    print("=" * 60)

    from app.test_management.report_sync import ReportSync
    from app.test_management.models import TestRun, TestExecution, ExecutionStatus

    rs = ReportSync(use_zentao=True)

    assert rs._use_zentao, "禅道报告同步应已启用"
    print(f"  ✓ 禅道报告同步已启用")

    # 模拟测试运行和执行结果
    run = TestRun(
        id=1,
        summary="E2E 测试运行 - 登录模块",
        build_name="build-001",
        plan_id=1,
        total_cases=10,
    )

    executions = [
        TestExecution(id=1, case_id=1, run_id=1, case_summary="正常登录测试",
                      run_summary=run.summary, status=ExecutionStatus.PASSED, duration_seconds=0.5),
        TestExecution(id=2, case_id=2, run_id=1, case_summary="错误密码测试",
                      run_summary=run.summary, status=ExecutionStatus.FAILED, duration_seconds=0.3),
        TestExecution(id=3, case_id=3, run_id=1, case_summary="空密码测试",
                      run_summary=run.summary, status=ExecutionStatus.PASSED, duration_seconds=0.2),
        TestExecution(id=4, case_id=4, run_id=1, case_summary="验证码测试",
                      run_summary=run.summary, status=ExecutionStatus.BLOCKED, duration_seconds=0.1),
        TestExecution(id=5, case_id=5, run_id=1, case_summary="记住密码测试",
                      run_summary=run.summary, status=ExecutionStatus.SKIPPED, duration_seconds=0.0),
    ]

    url = rs.upload_run_report_to_zentao(
        run, executions,
        product_id=3,
    )

    assert url, f"报告 URL 应存在: {url}"
    print(f"  ✓ 报告上传成功: {run.summary}")
    print(f"    URL: {url}")

    return url


def main():
    print("🧪 禅道集成端到端测试")
    print(f"   禅道地址: http://localhost:8081")
    print(f"   产品: ZentaoTest (ID: 3)")
    print(f"   执行: Sprint1 (ID: 12)")

    all_passed = True
    results = {}

    tests = [
        ("文档管理", test_document_manager),
        ("任务拆解", test_task_decomposer),
        ("Bug 集成", test_bug_integration),
        ("报告同步", test_report_sync),
    ]

    for name, test_func in tests:
        try:
            result = test_func()
            results[name] = result
        except Exception as e:
            all_passed = False
            print(f"\n  ✗ 失败: {e}")
            import traceback
            traceback.print_exc()
            results[name] = None

    # 汇总
    print("\n" + "=" * 60)
    print("📊 测试汇总")
    print("=" * 60)
    for name, result in results.items():
        status = "✓ 通过" if result else "✗ 失败"
        print(f"  {status} — {name}")

    print()
    if all_passed:
        print("✅ 所有测试通过！禅道集成都工作正常。")
    else:
        print("❌ 部分测试失败，请检查上方日志。")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
