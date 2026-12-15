"""TestManager 总协调器 —— Facade 模式，统一入口。

职责：
1. 统一封装 TestCase / TestPlan / TestRun / Bug / Report 所有功能
2. 根据配置选择 Provider（目前仅 Kiwi，后续可扩展）
3. 懒加载各 Manager 实例
4. 提供工具注册函数，将所有 BaseTool 注册到 ToolRegistry
5. 协调跨模块工作流（如：导入 pytest 结果 → 自动建 Bug → 上传报告）
"""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.logging_config import get_logger

from .bug_integration import BugIntegration, JiraClient
from app.integrations.zentao_client import ZentaoClient
from .models import (
    Bug,
    BugStatus,
    ExecutionStatus,
    TestCase,
    TestExecution,
    TestPlan,
    TestPriority,
    TestRun,
)
from .report_sync import ConfluenceClient, ReportSync
from .testcase_tool import KiwiTestCaseManager
from .testplan_tool import KiwiTestPlanManager
from .testrun_tool import KiwiTestRunManager

logger = get_logger(__name__)


class TestManager:
    """测试管理总协调器（Facade）。

    统一对外接口，内部根据配置选择 Provider。
    所有 Manager 懒加载，避免启动时建立不必要的连接。
    """

    def __init__(self, provider: str = "kiwi") -> None:
        settings = get_settings()
        self._config = settings.test_management
        self._provider = provider or self._config.provider

        # 懒加载各 Manager
        self._case_mgr: KiwiTestCaseManager | None = None
        self._plan_mgr: KiwiTestPlanManager | None = None
        self._run_mgr: KiwiTestRunManager | None = None
        self._bug_integration: BugIntegration | None = None
        self._report_sync: ReportSync | None = None

        logger.info(f"TestManager 初始化，provider={self._provider}")

    # ---- 属性访问（懒加载） ----

    @property
    def enabled(self) -> bool:
        return self._config.enabled

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def case_manager(self) -> KiwiTestCaseManager:
        if self._case_mgr is None:
            self._case_mgr = KiwiTestCaseManager()
        return self._case_mgr

    @property
    def plan_manager(self) -> KiwiTestPlanManager:
        if self._plan_mgr is None:
            self._plan_mgr = KiwiTestPlanManager()
        return self._plan_mgr

    @property
    def run_manager(self) -> KiwiTestRunManager:
        if self._run_mgr is None:
            self._run_mgr = KiwiTestRunManager()
        return self._run_mgr

    @property
    def bug_integration(self) -> BugIntegration:
        if self._bug_integration is None:
            self._bug_integration = self._create_bug_integration()
        return self._bug_integration

    @property
    def report_sync(self) -> ReportSync:
        if self._report_sync is None:
            self._report_sync = self._create_report_sync()
        return self._report_sync

    # ---- 工厂方法 ----

    def _create_bug_integration(self) -> BugIntegration:
        """创建 BugIntegration 实例（支持 Jira 和禅道）。"""
        jira_cfg = self._config.jira
        base_url = jira_cfg.base_url if jira_cfg else ""
        username = jira_cfg.username if jira_cfg else ""
        api_token = jira_cfg.api_token if jira_cfg else ""
        project_key = jira_cfg.default_project if jira_cfg else ""
        issue_type = jira_cfg.bug_issue_type if jira_cfg else "Bug"

        jira_client = None
        if base_url and username and api_token:
            jira_client = JiraClient(
                base_url=base_url,
                username=username,
                api_token=api_token,
                verify_ssl=getattr(jira_cfg, 'verify_ssl', True) if jira_cfg else True,
                max_retries=getattr(jira_cfg, 'max_retries', 3) if jira_cfg else 3,
            )
            logger.info("Jira 客户端已初始化")
        else:
            logger.warning("Jira 配置不完整，Bug 集成将处于只读/禁用模式")

        # 禅道支持
        zentao_client = None
        use_zentao = False
        try:
            zentao_cfg = self._config.zentao
            if zentao_cfg and zentao_cfg.enabled:
                use_zentao = True
                if zentao_cfg.base_url and zentao_cfg.username and zentao_cfg.password:
                    zentao_client = ZentaoClient(
                        base_url=zentao_cfg.base_url,
                        username=zentao_cfg.username,
                        password=zentao_cfg.password,
                        timeout=zentao_cfg.timeout,
                    )
                    logger.info("禅道客户端已初始化（Bug 集成）")
        except Exception as e:
            logger.warning(f"禅道 Bug 集成初始化失败: {e}")

        return BugIntegration(
            jira_client=jira_client,
            zentao_client=zentao_client,
            project_key=project_key,
            issue_type=issue_type,
            auto_create_bugs=self._config.auto_create_bugs,
            use_zentao=use_zentao,
        )

    def _create_report_sync(self) -> ReportSync:
        """创建 ReportSync 实例（支持 Confluence 和禅道）。"""
        conf_cfg = self._config.confluence_report
        confluence_client = None

        if conf_cfg and conf_cfg.enabled and conf_cfg.base_url and conf_cfg.username:
            confluence_client = ConfluenceClient(
                base_url=conf_cfg.base_url,
                username=conf_cfg.username,
                api_token=conf_cfg.api_token,
            )
            logger.info("Confluence 客户端已初始化")

        # 禅道支持
        zentao_client = None
        use_zentao = False
        try:
            zentao_cfg = self._config.zentao
            if zentao_cfg and zentao_cfg.enabled:
                use_zentao = True
                if zentao_cfg.base_url and zentao_cfg.username and zentao_cfg.password:
                    zentao_client = ZentaoClient(
                        base_url=zentao_cfg.base_url,
                        username=zentao_cfg.username,
                        password=zentao_cfg.password,
                        timeout=zentao_cfg.timeout,
                    )
                    logger.info("禅道客户端已初始化（报告同步）")
        except Exception as e:
            logger.warning(f"禅道报告同步初始化失败: {e}")

        return ReportSync(
            confluence_client=confluence_client,
            zentao_client=zentao_client,
            space_key=conf_cfg.default_space if conf_cfg else "",
            parent_page_id=conf_cfg.default_parent_page_id if conf_cfg else "",
            enabled=conf_cfg.enabled if conf_cfg else False,
            use_zentao=use_zentao,
        )

    # ---- 便捷方法：产品/版本/构建 ----

    def list_products(self):
        return self.case_manager.list_products()

    def list_categories(self, product_id: int):
        return self.case_manager.list_categories(product_id)

    def list_components(self, product_id: int):
        return self.case_manager.list_components(product_id)

    # ---- 便捷方法：TestCase ----

    def create_case(self, **kwargs) -> TestCase:
        return self.case_manager.create_case(**kwargs)

    def get_case(self, case_id: int) -> TestCase | None:
        return self.case_manager.get_case(case_id)

    def search_cases(self, query: dict[str, Any]) -> list[TestCase]:
        return self.case_manager.search_cases(query)

    def update_case(self, case_id: int, **kwargs) -> TestCase:
        return self.case_manager.update_case(case_id, **kwargs)

    # ---- 便捷方法：TestPlan ----

    def create_plan(self, **kwargs) -> TestPlan:
        return self.plan_manager.create_plan(**kwargs)

    def get_plan(self, plan_id: int) -> TestPlan | None:
        return self.plan_manager.get_plan(plan_id)

    def search_plans(self, query: dict[str, Any]) -> list[TestPlan]:
        return self.plan_manager.search_plans(query)

    def add_cases_to_plan(self, plan_id: int, case_ids: list[int]) -> int:
        return self.plan_manager.add_cases(plan_id, case_ids)

    def list_plan_cases(self, plan_id: int) -> list[TestCase]:
        return self.plan_manager.list_cases(plan_id)

    # ---- 便捷方法：TestRun ----

    def create_run(self, **kwargs) -> TestRun:
        return self.run_manager.create_run(**kwargs)

    def get_run(self, run_id: int) -> TestRun | None:
        return self.run_manager.get_run(run_id)

    def search_runs(self, query: dict[str, Any]) -> list[TestRun]:
        return self.run_manager.search_runs(query)

    def list_executions(self, run_id: int) -> list[TestExecution]:
        return self.run_manager.list_executions(run_id)

    def update_execution(self, execution_id: int, status: ExecutionStatus, **kwargs) -> TestExecution:
        return self.run_manager.update_execution(execution_id, status, **kwargs)

    # ---- 工作流：pytest 全流程（导入 + 自动建 Bug + 上传报告） ----

    def import_pytest_and_process(
        self,
        run_id: int,
        report_path: str,
        *,
        create_missing_cases: bool = False,
        product_id: int = 0,
        category_id: int = 0,
        auto_create_bugs: bool | None = None,
        upload_report: bool = False,
    ) -> dict[str, Any]:
        """一站式：导入 pytest 结果 + 自动建 Bug + 上传报告。

        Args:
            run_id: TestRun ID
            report_path: pytest-json-report 文件路径
            create_missing_cases: 是否自动创建缺失用例
            product_id: 产品 ID
            category_id: 分类 ID
            auto_create_bugs: 是否自动建 Bug（None 用配置默认）
            upload_report: 是否上传 Confluence 报告

        Returns:
            汇总结果 dict
        """
        result: dict[str, Any] = {
            "import_result": {},
            "bugs_created": 0,
            "bugs_resolved": 0,
            "report_url": "",
        }

        # 1. 导入结果
        import_result = self.run_manager.import_pytest_results(
            run_id=run_id,
            report_path=report_path,
            create_missing_cases=create_missing_cases,
            product_id=product_id,
            category_id=category_id,
        )
        result["import_result"] = import_result

        # 2. 自动建 Bug（失败用例）
        should_create_bugs = (
            auto_create_bugs
            if auto_create_bugs is not None
            else self._config.auto_create_bugs
        )

        if should_create_bugs and import_result.get("failed", 0) > 0:
            bugs_created = self._create_bugs_for_failed_executions(run_id)
            result["bugs_created"] = bugs_created

        # 3. 上传报告
        if upload_report:
            run = self.get_run(run_id)
            if run:
                executions = self.list_executions(run_id)
                url = self.report_sync.upload_run_report(run, executions)
                result["report_url"] = url

        return result

    def _create_bugs_for_failed_executions(self, run_id: int) -> int:
        """为失败的执行创建 Bug，返回创建数量。"""
        executions = self.run_manager.list_executions(run_id)
        count = 0

        for exec_item in executions:
            # use_enum_values=True: status 可能是字符串
            status_val = str(exec_item.status).lower()
            if status_val == ExecutionStatus.FAILED.value:
                try:
                    bug = self.bug_integration.create_bug_from_failed_execution(exec_item)
                    if bug.external_id:
                        count += 1
                except Exception as e:
                    logger.warning(f"创建 Bug 失败 (execution={exec_item.id}): {e}")

        logger.info(f"为 Run {run_id} 创建了 {count} 个 Bug")
        return count

    # ---- 工作流：生成并上传报告 ----

    def generate_and_upload_run_report(self, run_id: int) -> str:
        """生成 TestRun 报告并上传到 Confluence，返回页面 URL。"""
        run = self.get_run(run_id)
        if not run:
            raise ValueError(f"TestRun 不存在: {run_id}")

        executions = self.list_executions(run_id)
        return self.report_sync.upload_run_report(run, executions)


# ============================================================
#  工具注册
# ============================================================

def register_tools(registry=None) -> int:
    """将所有测试管理工具注册到 ToolRegistry。

    Args:
        registry: ToolRegistry 实例，为 None 时自动获取全局 registry

    Returns:
        注册的工具数量
    """
    # 延迟导入避免循环依赖
    try:
        from app.tools.registry import get_tool_registry
    except ImportError:
        logger.warning("ToolRegistry 不可用，跳过工具注册")
        return 0

    if registry is None:
        try:
            registry = get_tool_registry()
        except Exception:
            logger.warning("获取全局 ToolRegistry 失败，跳过工具注册")
            return 0

    from .testcase_tool import CreateTestCaseTool, SearchTestCasesTool
    from .testplan_tool import AddCaseToPlanTool, CreateTestPlanTool, ListPlanCasesTool
    from .testrun_tool import CreateTestRunTool, ImportPytestResultsTool, UpdateExecutionTool

    tools = [
        SearchTestCasesTool(),
        CreateTestCaseTool(),
        CreateTestPlanTool(),
        AddCaseToPlanTool(),
        ListPlanCasesTool(),
        CreateTestRunTool(),
        UpdateExecutionTool(),
        ImportPytestResultsTool(),
    ]

    count = 0
    for tool in tools:
        try:
            setattr(tool, "category", "testing")
            registry.register(tool)
            count += 1
        except Exception as e:
            logger.warning(f"注册工具 {tool.name} 失败: {e}")

    logger.info(f"已注册 {count} 个测试管理工具")
    return count


# ============================================================
#  全局单例
# ============================================================

_test_manager_instance: TestManager | None = None


def get_test_manager() -> TestManager:
    """获取全局 TestManager 单例。"""
    global _test_manager_instance
    if _test_manager_instance is None:
        _test_manager_instance = TestManager()
    return _test_manager_instance


def reset_test_manager() -> None:
    """重置单例（测试用）。"""
    global _test_manager_instance
    _test_manager_instance = None
