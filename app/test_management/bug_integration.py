"""Bug 集成 —— Jira / 禅道 自动建 Bug + 状态同步。

功能：
1. 失败的 TestExecution → 自动在 Jira/禅道 创建 Bug
2. Bug 修复后再次测试通过 → 自动关闭/解决 Bug
3. 双向同步：查询 Bug 状态 → 同步到测试管理工具
"""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.integrations.jira_client import JiraClient, JiraError as JiraIntegrationError
from app.integrations.zentao_client import ZentaoClient, ZentaoError
from app.logging_config import get_logger

from .models import Bug, BugStatus, ExecutionStatus, TestExecution

logger = get_logger(__name__)


# ============================================================
#  BugIntegration 管理器
# ============================================================

class BugIntegration:
    """Bug 集成管理器。

    负责：
    - 失败用例 → 自动建 Jira Bug
    - 修复后重跑通过 → 自动关闭 Bug
    - Bug 状态双向同步
    """

    def __init__(
        self,
        jira_client: JiraClient | None = None,
        zentao_client: ZentaoClient | None = None,
        *,
        project_key: str = "",
        issue_type: str = "",
        auto_create_bugs: bool = True,
        auto_resolve_on_pass: bool = True,
        labels: list[str] | None = None,
        use_zentao: bool = False,
    ) -> None:
        settings = get_settings()
        jira_cfg = settings.integrations.jira
        zentao_cfg = settings.integrations.zentao

        # ---- Jira ----
        self._jira = jira_client
        self._project_key = project_key or jira_cfg.default_project
        self._issue_type = issue_type or jira_cfg.bug_issue_type
        self._auto_create_bugs = auto_create_bugs
        self._auto_resolve_on_pass = auto_resolve_on_pass
        self._labels = labels or jira_cfg.bug_default_labels
        self._bug_resolve_transition = jira_cfg.bug_resolve_transition
        self._default_priority = jira_cfg.bug_default_priority

        # 如果没有传入 jira_client，从配置创建
        if self._jira is None:
            if jira_cfg.base_url and jira_cfg.username and jira_cfg.api_token:
                self._jira = JiraClient(
                    base_url=jira_cfg.base_url,
                    username=jira_cfg.username,
                    api_token=jira_cfg.api_token,
                    timeout=jira_cfg.timeout,
                    verify_ssl=getattr(jira_cfg, 'verify_ssl', True),
                    max_retries=getattr(jira_cfg, 'max_retries', 3),
                )

        # ---- 禅道 ----
        self._use_zentao = use_zentao or zentao_cfg.enabled
        self._zentao = zentao_client
        self._zentao_cfg = zentao_cfg
        self._zentao_product_id: int | None = None

        if self._use_zentao and self._zentao is None:
            if zentao_cfg.base_url and zentao_cfg.username and zentao_cfg.password:
                self._zentao = ZentaoClient(
                    base_url=zentao_cfg.base_url,
                    username=zentao_cfg.username,
                    password=zentao_cfg.password,
                    timeout=zentao_cfg.timeout,
                )
                # 解析产品 ID
                if zentao_cfg.default_product:
                    self._zentao_product_id = self._resolve_zentao_product(zentao_cfg.default_product)

        # 执行 ID → Bug 外部 ID 的映射（内存缓存）
        self._execution_bug_map: dict[int, str] = {}

    # ---- 核心：失败用例建 Bug ----

    def create_bug_from_failed_execution(
        self,
        execution: TestExecution,
        *,
        project_key: str = "",
        priority: str = "",
        extra_info: str = "",
    ) -> Bug:
        """从失败的测试执行创建 Bug（Jira 或禅道）。

        Args:
            execution: 失败的 TestExecution
            project_key: Jira 项目 Key / 禅道产品（不填用默认）
            priority: Bug 优先级（默认用配置中的默认优先级）
            extra_info: 额外信息

        Returns:
            Bug 对象
        """
        if not self._auto_create_bugs:
            logger.info("自动建 Bug 已禁用，跳过")
            return Bug(summary=execution.case_summary, status=BugStatus.OPEN)

        # 禅道路径
        if self._use_zentao:
            return self._create_zentao_bug(execution, priority=priority, extra_info=extra_info)

        # Jira 路径
        return self._create_jira_bug(
            execution,
            project_key=project_key,
            priority=priority,
            extra_info=extra_info,
        )

    def _create_jira_bug(
        self,
        execution: TestExecution,
        *,
        project_key: str = "",
        priority: str = "",
        extra_info: str = "",
    ) -> Bug:
        """在 Jira 中创建 Bug。"""
        if not priority:
            priority = self._default_priority

        if not self._jira:
            logger.warning("Jira 客户端未配置，无法创建 Bug")
            return Bug(summary=execution.case_summary, status=BugStatus.OPEN)

        proj = project_key or self._project_key
        if not proj:
            raise JiraIntegrationError("未配置 Jira 项目 Key")

        # 构造 Bug 描述
        description = self._build_bug_description(execution, extra_info)
        summary = f"[测试失败] {execution.case_summary[:80]}"

        # 创建 Issue
        result = self._jira.create_issue(
            project_key=proj,
            summary=summary,
            description=description,
            issue_type=self._issue_type,
            priority=priority,
            labels=self._labels + [f"execution-{execution.id}"],
        )

        issue_key = result.get("key", "")
        issue_id = result.get("id", 0)
        url = f"{self._jira.base_url}/browse/{issue_key}" if issue_key else ""

        bug = Bug(
            id=issue_id,
            external_id=issue_key,
            summary=summary,
            description=description,
            status=BugStatus.OPEN,
            source="jira",
            project_key=proj,
            issue_type=self._issue_type,
            execution_id=execution.id,
            case_id=execution.case_id,
            run_id=execution.run_id,
            url=url,
        )

        # 记录映射
        self._execution_bug_map[execution.id] = issue_key

        logger.info(f"创建 Jira Bug: {issue_key} (执行 {execution.id})")
        return bug

    # ---- 辅助 ----

    @staticmethod
    def _build_bug_description(execution: TestExecution, extra_info: str) -> str:
        """构造 Bug 描述。"""
        lines = [
            "## 自动化测试失败报告",
            "",
            f"**测试用例**: {execution.case_summary}",
            f"**执行 ID**: {execution.id}",
            f"**测试运行**: {execution.run_summary} (ID: {execution.run_id})",
            f"**状态**: {execution.status}",
            "",
            "---",
            "",
        ]

        if execution.comments:
            lines.extend([
                "## 执行日志",
                "",
            ])
            for c in execution.comments[-5:]:  # 最新 5 条
                lines.append(f"```\n{c}\n```\n")

        if extra_info:
            lines.extend([
                "## 附加信息",
                "",
                extra_info,
                "",
            ])

        lines.extend([
            "---",
            "*此 Bug 由自动化测试系统自动创建*",
        ])

        return "\n".join(lines)


    # ============================================================
    #  禅道 Bug 方法
    # ============================================================

    def _create_zentao_bug(
        self,
        execution: TestExecution,
        *,
        priority: str = "",
        extra_info: str = "",
        product_id: int | str | None = None,
    ) -> Bug:
        """在禅道中创建 Bug。"""
        if not self._zentao:
            logger.warning("禅道客户端未配置，无法创建 Bug")
            return Bug(summary=execution.case_summary, status=BugStatus.OPEN)

        # 解析产品 ID
        if product_id is None:
            product_id = self._zentao_product_id
        if product_id is None:
            raise ZentaoError("未配置禅道产品，无法创建 Bug")
        product_id = self._resolve_zentao_product(product_id)

        # 构造 Bug 信息
        description = self._build_bug_description(execution, extra_info)
        # 禅道 Bug 的 steps 字段用 HTML 格式
        steps_html = self._description_to_zentao_steps(execution, extra_info)
        summary = f"[测试失败] {execution.case_summary[:80]}"

        # 优先级映射
        severity = self._zentao_cfg.bug_default_severity
        pri = self._zentao_cfg.bug_default_pri
        bug_type = self._zentao_cfg.bug_default_type

        keywords = ",".join(self._labels) if self._labels else f"execution-{execution.id}"

        # 创建 Bug
        result = self._zentao.create_bug(
            product_id=product_id,
            title=summary,
            steps=steps_html,
            severity=severity,
            pri=pri,
            bug_type=bug_type,
            keywords=keywords,
        )

        bug_id = str(result.get("id", ""))
        url = f"{self._zentao._base_url}/bug-view-{bug_id}.html" if bug_id else ""

        bug = Bug(
            id=int(bug_id) if bug_id.isdigit() else 0,
            external_id=bug_id,
            summary=summary,
            description=description,
            status=BugStatus.OPEN,
            source="zentao",
            project_key=str(product_id),
            issue_type=bug_type,
            execution_id=execution.id,
            case_id=execution.case_id,
            run_id=execution.run_id,
            url=url,
        )

        # 记录映射
        self._execution_bug_map[execution.id] = bug_id

        logger.info(f"创建禅道 Bug #{bug_id}: {summary} (执行 {execution.id})")
        return bug

    def resolve_bug_on_pass(
        self,
        execution: TestExecution,
        *,
        transition_name: str = "",
        comment: str = "",
    ) -> bool:
        """当失败的用例重跑通过时，自动关闭关联的 Bug。

        支持 Jira 和禅道两种后端。
        """
        if not self._auto_resolve_on_pass:
            return False

        # 注意：PlatformBaseModel use_enum_values=True，status 可能是字符串
        status_val = str(execution.status).lower()
        if status_val != ExecutionStatus.PASSED.value:
            return False

        # 查找关联的 Bug
        bug_id = self._execution_bug_map.get(execution.id)
        if not bug_id:
            if execution.bug_ids:
                bug_id = execution.bug_ids[0]
            else:
                logger.debug(f"执行 {execution.id} 没有关联 Bug，跳过")
                return False

        # 禅道路径
        if self._use_zentao:
            return self._resolve_zentao_bug(bug_id, comment=comment, execution_id=execution.id)

        # Jira 路径
        return self._resolve_jira_bug(
            bug_id,
            transition_name=transition_name,
            comment=comment,
            execution_id=execution.id,
        )

    def _resolve_jira_bug(
        self, issue_key: str, *, transition_name: str = "",
        comment: str = "", execution_id: int = 0,
    ) -> bool:
        """关闭/解决 Jira Bug。"""
        if not transition_name:
            transition_name = self._bug_resolve_transition

        if not self._jira:
            return False

        full_comment = (
            f"自动化测试重跑已通过（Execution ID: {execution_id}）。\n"
            f"该 Bug 已被自动标记为 {transition_name}。\n"
            f"{comment}"
        )
        self._jira.add_comment(issue_key, full_comment)

        success = self._jira.transition_issue(issue_key, transition_name)
        if success:
            logger.info(f"Jira Bug {issue_key} 已自动流转到 '{transition_name}'")
            self._execution_bug_map.pop(execution_id, None)

        return success

    def _resolve_zentao_bug(
        self, bug_id: str, *, comment: str = "", execution_id: int = 0,
    ) -> bool:
        """解决/关闭禅道 Bug。"""
        if not self._zentao:
            return False

        full_comment = (
            f"自动化测试重跑已通过（Execution ID: {execution_id}）。\n"
            f"该 Bug 已被自动标记为已解决。\n"
            f"{comment}"
        )

        try:
            self._zentao.resolve_bug(
                bug_id,
                resolution="fixed",
                comment=full_comment,
            )
            logger.info(f"禅道 Bug #{bug_id} 已自动解决")
            self._execution_bug_map.pop(execution_id, None)
            return True
        except Exception as e:
            logger.warning(f"解决禅道 Bug #{bug_id} 失败: {e}")
            # 尝试直接关闭
            try:
                self._zentao.close_bug(bug_id, comment=full_comment)
                logger.info(f"禅道 Bug #{bug_id} 已自动关闭")
                self._execution_bug_map.pop(execution_id, None)
                return True
            except Exception as e2:
                logger.warning(f"关闭禅道 Bug #{bug_id} 也失败: {e2}")
                return False

    def sync_bug_status(self, bug: Bug) -> BugStatus:
        """从 Jira/禅道 同步 Bug 状态。"""
        if not bug.external_id:
            return bug.status

        if self._use_zentao and self._zentao:
            try:
                zentao_bug = self._zentao.get_bug(bug.external_id)
                zentao_status = str(zentao_bug.get("status", ""))
                return _zentao_status_to_bug_status(zentao_status)
            except Exception as e:
                logger.warning(f"同步禅道 Bug 状态失败: {e}")
                return bug.status

        if self._jira:
            try:
                jira_status = self._jira.get_issue_status(bug.external_id)
                return _jira_status_to_bug_status(jira_status)
            except Exception as e:
                logger.warning(f"同步 Jira Bug 状态失败: {e}")
                return bug.status

        return bug.status

    # ---- 禅道辅助 ----

    def _resolve_zentao_product(self, product: int | str) -> int:
        """解析禅道产品（支持 ID 或名称）。"""
        if isinstance(product, int) or (isinstance(product, str) and product.isdigit()):
            return int(product)
        # 按名称查找
        if not self._zentao:
            raise ZentaoError("禅道客户端未初始化")
        products = self._zentao.list_products()
        for p in products:
            if p.get("name") == product:
                return int(p["id"])
        raise ZentaoError(f"未找到禅道产品: {product}")

    @staticmethod
    def _description_to_zentao_steps(execution: TestExecution, extra_info: str) -> str:
        """将 Bug 描述转换为禅道 Bug 的 steps 字段（HTML 格式）。"""
        steps_parts = [
            f"<p><strong>测试用例:</strong> {execution.case_summary}</p>",
            f"<p><strong>执行 ID:</strong> {execution.id}</p>",
            f"<p><strong>状态:</strong> {execution.status}</p>",
        ]
        if execution.comments:
            steps_parts.append("<p><strong>执行日志:</strong></p>")
            for c in execution.comments[-5:]:
                steps_parts.append(f"<pre>{c}</pre>")
        if extra_info:
            steps_parts.append(f"<p><strong>附加信息:</strong></p><p>{extra_info}</p>")
        steps_parts.append("<p><em>此 Bug 由自动化测试系统自动创建</em></p>")
        return "\n".join(steps_parts)


def _zentao_status_to_bug_status(zentao_status: str) -> BugStatus:
    """禅道 Bug 状态映射到 BugStatus。"""
    s = zentao_status.lower()
    if "closed" in s or "关闭" in s:
        return BugStatus.CLOSED
    if "resolved" in s or "解决" in s:
        return BugStatus.RESOLVED
    if "active" in s or "激活" in s or "打开" in s:
        return BugStatus.IN_PROGRESS
    return BugStatus.OPEN


def _jira_status_to_bug_status(jira_status: str) -> BugStatus:
    """Jira 状态名映射到 BugStatus。"""
    s = jira_status.lower()
    if "close" in s or "done" in s or "resolved" in s or "已关闭" in s or "已解决" in s:
        return BugStatus.CLOSED
    if "progress" in s or "in progress" in s or "进行" in s or "打开" in s:
        return BugStatus.IN_PROGRESS
    if "reopen" in s:
        return BugStatus.REOPENED
    if "open" in s or "todo" in s or "待办" in s or "新建" in s:
        return BugStatus.OPEN
    return BugStatus.OPEN
