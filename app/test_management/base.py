"""测试管理抽象基类 —— 可插拔接口。

未来更换 TestRail / Zephyr 等工具时，只需实现这些基类。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from .models import (
    Build,
    Category,
    Component,
    Product,
    ProductVersion,
    TestCase,
    TestExecution,
    TestPlan,
    TestRun,
    Bug,
    BugStatus,
    ExecutionStatus,
)


# ============================================================
#  产品/版本/构建 管理
# ============================================================

class BaseProductManager(ABC):
    """产品管理抽象基类。"""

    @abstractmethod
    def list_products(self) -> list[Product]:
        """列出所有产品。"""
        ...

    @abstractmethod
    def get_product(self, product_id: int) -> Product | None:
        """根据 ID 获取产品。"""
        ...

    @abstractmethod
    def list_versions(self, product_id: int) -> list[ProductVersion]:
        """列出产品的所有版本。"""
        ...

    @abstractmethod
    def list_builds(self, version_id: int) -> list[Build]:
        """列出版本的所有构建。"""
        ...

    @abstractmethod
    def list_categories(self, product_id: int) -> list[Category]:
        """列出产品的所有测试用例分类。"""
        ...

    @abstractmethod
    def list_components(self, product_id: int) -> list[Component]:
        """列出产品的所有组件。"""
        ...


# ============================================================
#  TestCase 管理
# ============================================================

class BaseTestCaseManager(ABC):
    """测试用例管理抽象基类。"""

    @abstractmethod
    def create_case(self, **kwargs) -> TestCase:
        """创建测试用例。"""
        ...

    @abstractmethod
    def get_case(self, case_id: int) -> TestCase | None:
        """根据 ID 获取用例。"""
        ...

    @abstractmethod
    def search_cases(self, query: dict[str, Any]) -> list[TestCase]:
        """搜索测试用例。"""
        ...

    @abstractmethod
    def update_case(self, case_id: int, **kwargs) -> TestCase:
        """更新测试用例。"""
        ...

    @abstractmethod
    def add_tag(self, case_id: int, tag: str) -> None:
        """添加标签。"""
        ...

    @abstractmethod
    def add_comment(self, case_id: int, comment: str) -> None:
        """添加评论。"""
        ...


# ============================================================
#  TestPlan 管理
# ============================================================

class BaseTestPlanManager(ABC):
    """测试计划管理抽象基类。"""

    @abstractmethod
    def create_plan(self, **kwargs) -> TestPlan:
        """创建测试计划。"""
        ...

    @abstractmethod
    def get_plan(self, plan_id: int) -> TestPlan | None:
        """根据 ID 获取计划。"""
        ...

    @abstractmethod
    def search_plans(self, query: dict[str, Any]) -> list[TestPlan]:
        """搜索测试计划。"""
        ...

    @abstractmethod
    def update_plan(self, plan_id: int, **kwargs) -> TestPlan:
        """更新测试计划。"""
        ...

    @abstractmethod
    def add_case(self, plan_id: int, case_id: int) -> None:
        """向计划添加用例。"""
        ...

    @abstractmethod
    def remove_case(self, plan_id: int, case_id: int) -> None:
        """从计划移除用例。"""
        ...

    @abstractmethod
    def list_cases(self, plan_id: int) -> list[TestCase]:
        """列出计划中的所有用例。"""
        ...


# ============================================================
#  TestRun / TestExecution 管理
# ============================================================

class BaseTestRunManager(ABC):
    """测试运行管理抽象基类。"""

    @abstractmethod
    def create_run(self, **kwargs) -> TestRun:
        """创建测试运行。"""
        ...

    @abstractmethod
    def get_run(self, run_id: int) -> TestRun | None:
        """根据 ID 获取运行。"""
        ...

    @abstractmethod
    def search_runs(self, query: dict[str, Any]) -> list[TestRun]:
        """搜索测试运行。"""
        ...

    @abstractmethod
    def update_run(self, run_id: int, **kwargs) -> TestRun:
        """更新测试运行。"""
        ...

    @abstractmethod
    def add_case(self, run_id: int, case_id: int) -> TestExecution:
        """向运行添加用例（创建 TestExecution）。"""
        ...

    @abstractmethod
    def list_executions(self, run_id: int) -> list[TestExecution]:
        """列出运行的所有执行记录。"""
        ...

    @abstractmethod
    def update_execution(
        self,
        execution_id: int,
        status: ExecutionStatus,
        **kwargs,
    ) -> TestExecution:
        """更新执行状态（PASS/FAIL/BLOCKED 等）。"""
        ...

    @abstractmethod
    def add_execution_comment(self, execution_id: int, comment: str) -> None:
        """给执行记录添加评论。"""
        ...

    @abstractmethod
    def import_pytest_results(self, run_id: int, report_path: str) -> dict[str, Any]:
        """导入 pytest JSON 报告结果。"""
        ...


# ============================================================
#  Bug 管理
# ============================================================

class BaseBugManager(ABC):
    """Bug 管理抽象基类。"""

    @abstractmethod
    def create_bug(self, **kwargs) -> Bug:
        """创建 Bug。"""
        ...

    @abstractmethod
    def get_bug(self, bug_id: int) -> Bug | None:
        """获取 Bug。"""
        ...

    @abstractmethod
    def update_bug_status(self, bug_id: int, status: BugStatus) -> Bug:
        """更新 Bug 状态。"""
        ...

    @abstractmethod
    def link_to_execution(self, bug_id: int, execution_id: int) -> None:
        """关联 Bug 到测试执行。"""
        ...

    @abstractmethod
    def create_bug_from_failed_execution(
        self,
        execution: TestExecution,
        **kwargs,
    ) -> Bug:
        """从失败的测试执行自动创建 Bug。"""
        ...

    @abstractmethod
    def sync_bug_status(self, bug: Bug) -> BugStatus:
        """同步 Bug 状态（从外部系统拉取最新状态）。"""
        ...


# ============================================================
#  报告同步
# ============================================================

class BaseReportSyncer(ABC):
    """报告同步抽象基类。"""

    @abstractmethod
    def generate_run_report(self, run_id: int) -> str:
        """生成测试运行报告（HTML）。"""
        ...

    @abstractmethod
    def generate_plan_report(self, plan_id: int) -> str:
        """生成测试计划汇总报告（HTML）。"""
        ...

    @abstractmethod
    def upload_report(
        self,
        title: str,
        html_content: str,
        **kwargs,
    ) -> str:
        """上传报告到外部系统（返回 URL）。"""
        ...
