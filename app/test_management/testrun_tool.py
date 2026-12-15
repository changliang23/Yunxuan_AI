"""TestRun + TestExecution 管理 —— Kiwi TCMS 实现。

支持：
- 创建 TestRun
- 添加/删除用例
- 更新执行状态（PASS/FAIL/BLOCKED/SKIP）
- 批量导入 pytest 结果（pytest-json-report 格式）
- 批量导入 Playwright 结果
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.logging_config import get_logger
from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

from .base import BaseTestRunManager
from .kiwi_client import KiwiTCMSClient
from .models import ExecutionStatus, TestExecution, TestRun

logger = get_logger(__name__)


class KiwiTestRunManager(BaseTestRunManager):
    """Kiwi TCMS TestRun 管理器。"""

    def __init__(
        self,
        client: KiwiTCMSClient | None = None,
    ) -> None:
        self._client = client or KiwiTCMSClient()
        self._status_map: dict[str, int] | None = None

    def _get_status_map(self) -> dict[str, int]:
        if self._status_map is None:
            self._status_map = self._client.get_status_map()
        return self._status_map

    def _status_to_id(self, status: ExecutionStatus | str) -> int:
        """执行状态转 Kiwi 状态 ID。"""
        status_map = self._get_status_map()
        s = status.value if isinstance(status, ExecutionStatus) else status.lower()
        return status_map.get(s, status_map.get("failed", 5))

    def _id_to_status(self, status_id: int | str) -> ExecutionStatus:
        """Kiwi 状态 ID 转枚举。"""
        status_map = self._get_status_map()
        for name, sid in status_map.items():
            if str(sid) == str(status_id):
                try:
                    return ExecutionStatus(name.lower())
                except ValueError:
                    return ExecutionStatus.FAILED
        return ExecutionStatus.IDLE

    # ---- TestRun CRUD ----

    def create_run(
        self,
        summary: str,
        plan_id: int,
        build_id: int,
        manager_id: int = 0,
        notes: str = "",
        case_ids: list[int] | None = None,
        **kwargs,
    ) -> TestRun:
        """创建测试运行。"""
        values: dict[str, Any] = {
            "summary": summary,
            "plan": plan_id,
            "build": build_id,
            "notes": notes,
        }
        if manager_id:
            values["manager"] = manager_id
        else:
            # Kiwi TCMS 要求 manager 字段，自动获取当前用户 ID
            values["manager"] = self._get_current_user_id()

        raw = self._client.create_testrun(values)
        run_id = raw["id"]

        # 添加用例到运行
        if case_ids:
            for case_id in case_ids:
                try:
                    self._client.add_run_case(run_id, case_id)
                except Exception:
                    logger.warning(f"添加用例 {case_id} 到运行 {run_id} 失败")

        return self._raw_to_run(raw)

    def _get_current_user_id(self) -> int:
        """获取当前登录用户的 ID。"""
        try:
            users = self._client.call("User.filter", {})
            if users:
                return users[0]["id"]
        except Exception:
            pass
        return 1  # fallback

    def get_run(self, run_id: int) -> TestRun | None:
        """根据 ID 获取运行。"""
        runs = self._client.filter_testruns({"id": run_id})
        if not runs:
            return None
        return self._raw_to_run(runs[0])

    def search_runs(self, query: dict[str, Any]) -> list[TestRun]:
        """搜索测试运行。"""
        raw = self._client.filter_testruns(query)
        return [self._raw_to_run(r) for r in raw]

    def update_run(self, run_id: int, **kwargs) -> TestRun:
        """更新测试运行。"""
        values: dict[str, Any] = {}
        if "summary" in kwargs:
            values["summary"] = kwargs["summary"]
        if "notes" in kwargs:
            values["notes"] = kwargs["notes"]

        raw = self._client.update_testrun(run_id, values)
        return self._raw_to_run(raw)

    # ---- 用例与执行 ----

    def add_case(self, run_id: int, case_id: int) -> TestExecution:
        """向运行添加用例（创建 TestExecution）。"""
        executions = self._client.add_run_case(run_id, case_id)
        if not executions:
            raise RuntimeError(f"添加用例失败: run={run_id}, case={case_id}")
        raw = executions[0] if isinstance(executions, list) else executions
        return self._raw_to_execution(raw)

    def add_cases(self, run_id: int, case_ids: list[int]) -> list[TestExecution]:
        """批量添加用例。"""
        results = []
        for cid in case_ids:
            try:
                exec_item = self.add_case(run_id, cid)
                results.append(exec_item)
            except Exception as e:
                logger.warning(f"添加用例 {cid} 失败: {e}")
        return results

    def list_executions(self, run_id: int) -> list[TestExecution]:
        """列出运行的所有执行记录。"""
        raw = self._client.filter_executions({"run": run_id})
        return [self._raw_to_execution(r) for r in raw]

    def update_execution(
        self,
        execution_id: int,
        status: ExecutionStatus,
        *,
        comment: str = "",
        duration_seconds: float = 0.0,
        **kwargs,
    ) -> TestExecution:
        """更新执行状态。"""
        status_id = self._status_to_id(status)
        values: dict[str, Any] = {"status": status_id}

        raw = self._client.update_execution(execution_id, values)

        # 添加评论
        if comment:
            try:
                self._client.add_execution_comment(execution_id, comment)
            except Exception as e:
                logger.warning(f"添加执行评论失败: {e}")

        result = self._raw_to_execution(raw)
        result.status = status
        return result

    def add_execution_comment(self, execution_id: int, comment: str) -> None:
        """给执行记录添加评论。"""
        self._client.add_execution_comment(execution_id, comment)

    # ---- 批量导入：pytest ----

    def import_pytest_results(
        self,
        run_id: int,
        report_path: str,
        *,
        create_missing_cases: bool = False,
        product_id: int = 0,
        category_id: int = 0,
    ) -> dict[str, Any]:
        """导入 pytest-json-report 格式的结果。

        pytest-json-report 格式：
        {
          "tests": [
            {
              "nodeid": "tests/test_foo.py::test_bar",
              "outcome": "passed" | "failed" | "skipped" | "error",
              "duration": 1.23,
              "longrepr": "..."
            }
          ],
          "summary": { "passed": 10, "failed": 2, ... }
        }

        约定：用例 summary 用 pytest nodeid。
        如果用例不存在，可选择自动创建。
        """
        report_path = Path(report_path)
        if not report_path.exists():
            raise FileNotFoundError(f"pytest 报告不存在: {report_path}")

        with open(report_path, "r", encoding="utf-8") as f:
            report_data = json.load(f)

        tests = report_data.get("tests", [])
        summary = report_data.get("summary", {})

        results: dict[str, Any] = {
            "total": len(tests),
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "error": 0,
            "created_cases": 0,
            "updated_executions": 0,
        }

        from .testcase_tool import KiwiTestCaseManager
        case_mgr = KiwiTestCaseManager(self._client)

        for test in tests:
            nodeid = test.get("nodeid", "")
            outcome = test.get("outcome", "")
            duration = test.get("duration", 0)
            longrepr = test.get("longrepr", "")

            # 1. 查找或创建用例
            cases = case_mgr.search_cases({"summary": nodeid})
            if cases:
                case = cases[0]
            elif create_missing_cases and product_id:
                case = case_mgr.create_case(
                    summary=nodeid,
                    text=f"自动化测试: {nodeid}",
                    product_id=product_id,
                    category_id=category_id,
                )
                results["created_cases"] += 1
            else:
                logger.debug(f"跳过未找到的用例: {nodeid}")
                continue

            # 2. 确保用例已在 TestRun 中
            executions = self._client.filter_executions({
                "run": run_id,
                "case": case.id,
            })

            if executions:
                exec_id = executions[0]["id"]
            else:
                exec_item = self.add_case(run_id, case.id)
                exec_id = exec_item.id

            # 3. 映射状态
            status = _pytest_outcome_to_status(outcome)
            comment = ""
            if status == ExecutionStatus.FAILED and longrepr:
                comment = f"失败原因:\n{longrepr[:2000]}"

            # 4. 更新执行状态
            self.update_execution(
                exec_id,
                status,
                comment=comment,
                duration_seconds=duration,
            )
            results["updated_executions"] += 1

            # 统计
            if status == ExecutionStatus.PASSED:
                results["passed"] += 1
            elif status == ExecutionStatus.FAILED:
                results["failed"] += 1
            elif status == ExecutionStatus.SKIPPED:
                results["skipped"] += 1
            elif status == ExecutionStatus.ERROR:
                results["error"] += 1

        logger.info(
            f"pytest 结果导入完成: {results['updated_executions']}/{results['total']} "
            f"(passed={results['passed']}, failed={results['failed']}, "
            f"skipped={results['skipped']})"
        )
        return results

    # ---- 辅助：raw -> model ----

    def _raw_to_run(self, raw: dict[str, Any]) -> TestRun:
        return TestRun(
            id=raw.get("id", 0),
            summary=raw.get("summary", ""),
            notes=raw.get("notes", ""),
            plan_id=raw.get("plan_id", raw.get("plan", 0)),
            plan_name=raw.get("plan__name", ""),
            build_id=raw.get("build_id", raw.get("build", 0)),
            build_name=raw.get("build__name", ""),
            manager_name=raw.get("manager__username", ""),
        )

    def _raw_to_execution(self, raw: dict[str, Any]) -> TestExecution:
        status_id = raw.get("status", 0)
        return TestExecution(
            id=raw.get("id", 0),
            case_id=raw.get("case_id", raw.get("case", 0)),
            case_summary=raw.get("case__summary", ""),
            run_id=raw.get("run_id", raw.get("run", 0)),
            status=self._id_to_status(status_id),
            tested_by=raw.get("tested_by__username") or "",
            assignee=raw.get("assignee__username") or "",
            build_id=raw.get("build_id", raw.get("build", 0)),
            build_name=raw.get("build__name", ""),
            duration_seconds=raw.get("duration", 0) or 0,
        )


def _pytest_outcome_to_status(outcome: str) -> ExecutionStatus:
    """pytest 结果状态映射。"""
    mapping = {
        "passed": ExecutionStatus.PASSED,
        "failed": ExecutionStatus.FAILED,
        "skipped": ExecutionStatus.SKIPPED,
        "error": ExecutionStatus.ERROR,
        "xfailed": ExecutionStatus.FAILED,
        "xpassed": ExecutionStatus.PASSED,
    }
    return mapping.get(outcome.lower(), ExecutionStatus.BLOCKED)


# ============================================================
#  BaseTool 实现
# ============================================================

class CreateTestRunInput(BaseModel):
    summary: str = Field(..., description="测试运行标题")
    plan_id: int = Field(..., description="测试计划 ID")
    build_id: int = Field(..., description="构建 ID")
    notes: str = Field("", description="备注")


class CreateTestRunOutput(BaseModel):
    run_id: int = Field(description="运行 ID")
    summary: str = Field(description="运行标题")
    url: str = Field("", description="运行 URL")


class CreateTestRunTool(BaseTool):
    """创建测试运行（WRITE）。"""
    name = "testm_create_run"
    description = "创建新的测试运行（TestRun）"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return CreateTestRunInput

    @property
    def output_model(self):
        return CreateTestRunOutput

    def __init__(self, manager: KiwiTestRunManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_run_manager()
        run = mgr.create_run(
            summary=validated_input.summary,
            plan_id=validated_input.plan_id,
            build_id=validated_input.build_id,
            notes=validated_input.notes,
        )
        return ToolResult(
            success=True,
            data=CreateTestRunOutput(run_id=run.id, summary=run.summary),
        )


class UpdateExecutionInput(BaseModel):
    execution_id: int = Field(..., description="执行记录 ID")
    status: str = Field(..., description="状态: passed/failed/blocked/skipped/error")
    comment: str = Field("", description="评论/备注")


class UpdateExecutionOutput(BaseModel):
    execution_id: int = Field(description="执行 ID")
    status: str = Field(description="新状态")


class UpdateExecutionTool(BaseTool):
    """更新测试执行状态（WRITE）。"""
    name = "testm_update_execution"
    description = "更新测试执行的状态（passed/failed/blocked 等）"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return UpdateExecutionInput

    @property
    def output_model(self):
        return UpdateExecutionOutput

    def __init__(self, manager: KiwiTestRunManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_run_manager()
        try:
            status = ExecutionStatus(validated_input.status.lower())
        except ValueError:
            status = ExecutionStatus.FAILED

        exec_item = mgr.update_execution(
            validated_input.execution_id,
            status,
            comment=validated_input.comment,
        )
        return ToolResult(
            success=True,
            data=UpdateExecutionOutput(
                execution_id=exec_item.id,
                status=str(exec_item.status.value if hasattr(exec_item.status, 'value') else exec_item.status),
            ),
        )


class ImportPytestResultsInput(BaseModel):
    run_id: int = Field(..., description="测试运行 ID")
    report_path: str = Field(..., description="pytest-json-report JSON 文件路径")
    create_missing_cases: bool = Field(False, description="是否自动创建不存在的用例")
    product_id: int = Field(0, description="产品 ID（自动创建用例时需要）")
    category_id: int = Field(0, description="分类 ID")


class ImportPytestResultsOutput(BaseModel):
    run_id: int = Field(description="运行 ID")
    total: int = Field(description="总用例数")
    passed: int = Field(description="通过数")
    failed: int = Field(description="失败数")
    skipped: int = Field(description="跳过数")
    error: int = Field(description="错误数")
    updated_executions: int = Field(description="更新的执行数")
    created_cases: int = Field(description="新创建的用例数")


class ImportPytestResultsTool(BaseTool):
    """导入 pytest 结果（WRITE）。"""
    name = "testm_import_pytest"
    description = "导入 pytest-json-report 格式的测试结果到 TestRun"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return ImportPytestResultsInput

    @property
    def output_model(self):
        return ImportPytestResultsOutput

    def __init__(self, manager: KiwiTestRunManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_run_manager()
        result = mgr.import_pytest_results(
            run_id=validated_input.run_id,
            report_path=validated_input.report_path,
            create_missing_cases=validated_input.create_missing_cases,
            product_id=validated_input.product_id,
            category_id=validated_input.category_id,
        )
        return ToolResult(
            success=True,
            data=ImportPytestResultsOutput(**result),
        )


# 单例缓存
_run_manager_instance: KiwiTestRunManager | None = None


def _default_run_manager() -> KiwiTestRunManager:
    global _run_manager_instance
    if _run_manager_instance is None:
        _run_manager_instance = KiwiTestRunManager()
    return _run_manager_instance
