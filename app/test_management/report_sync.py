"""报告同步 —— 生成测试报告并上传到 Confluence / 禅道。

功能：
1. 生成 TestRun 详细报告（HTML）
2. 生成 TestPlan 汇总报告（HTML）
3. 上传到 Confluence 指定 Space / 父页面
4. 上传到禅道文档库

支持 Confluence（Atlassian Cloud / Server）和禅道开源版文档库。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.config import get_settings
from app.integrations.confluence_client import (
    ConfluenceClient,
    ConfluenceError as ConfluenceSyncError,
)
from app.integrations.zentao_client import ZentaoClient, ZentaoError
from app.logging_config import get_logger

from .models import ExecutionStatus, TestExecution, TestPlan, TestRun

logger = get_logger(__name__)


# ============================================================
#  报告生成器
# ============================================================

class ReportGenerator:
    """测试报告生成器。

    生成 Confluence Storage Format (XHTML) 和 标准 HTML 两种格式。
    """

    # ---- TestRun 报告 ----

    @staticmethod
    def generate_run_report_html(
        run: TestRun,
        executions: list[TestExecution],
        *,
        include_details: bool = True,
    ) -> str:
        """生成 TestRun 报告（标准 HTML，不用于 Confluence）。"""
        # 注意：PlatformBaseModel use_enum_values=True，status 是字符串
        def _is(exec_item: TestExecution, s: ExecutionStatus) -> bool:
            return str(exec_item.status).lower() == s.value

        total = len(executions)
        passed = sum(1 for e in executions if _is(e, ExecutionStatus.PASSED))
        failed = sum(1 for e in executions if _is(e, ExecutionStatus.FAILED))
        blocked = sum(1 for e in executions if _is(e, ExecutionStatus.BLOCKED))
        skipped = sum(1 for e in executions if _is(e, ExecutionStatus.SKIPPED))
        error = sum(1 for e in executions if _is(e, ExecutionStatus.ERROR))
        pass_rate = (passed / total * 100) if total > 0 else 0.0

        # 状态颜色（status 是字符串）
        def status_color(status_val: str) -> str:
            s = str(status_val).lower()
            return {
                "passed": "#22c55e",
                "failed": "#ef4444",
                "blocked": "#f59e0b",
                "skipped": "#6b7280",
                "error": "#dc2626",
            }.get(s, "#6b7280")

        # 执行列表
        exec_rows = ""
        for i, e in enumerate(executions, 1):
            color = status_color(e.status)
            exec_rows += f"""
            <tr>
                <td>{i}</td>
                <td>{e.case_summary}</td>
                <td style="color: {color}; font-weight: bold;">{str(e.status).upper()}</td>
                <td>{e.duration_seconds:.2f}s</td>
            </tr>"""

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>测试报告 - {run.summary}</title>
    <style>
        body {{ font-family: -apple-system, sans-serif; margin: 20px; color: #1e293b; }}
        h1 {{ color: #0f172a; }}
        .summary-box {{ background: #f1f5f9; padding: 20px; border-radius: 8px; margin: 20px 0; }}
        .stats {{ display: flex; gap: 30px; margin: 15px 0; }}
        .stat-item {{ text-align: center; }}
        .stat-value {{ font-size: 32px; font-weight: bold; }}
        .stat-label {{ color: #64748b; font-size: 14px; }}
        table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
        th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #e2e8f0; }}
        th {{ background: #f8fafc; font-weight: 600; }}
        tr:hover {{ background: #f8fafc; }}
        .footer {{ margin-top: 30px; color: #94a3b8; font-size: 12px; }}
    </style>
</head>
<body>
    <h1>🧪 测试运行报告</h1>
    <p><strong>运行名称:</strong> {run.summary}</p>
    <p><strong>运行 ID:</strong> {run.id}</p>
    <p><strong>构建版本:</strong> {run.build_name}</p>

    <div class="summary-box">
        <h3>📊 汇总</h3>
        <div class="stats">
            <div class="stat-item">
                <div class="stat-value">{total}</div>
                <div class="stat-label">总用例</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #22c55e">{passed}</div>
                <div class="stat-label">通过</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #ef4444">{failed}</div>
                <div class="stat-label">失败</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #f59e0b">{blocked}</div>
                <div class="stat-label">阻塞</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="color: #6b7280">{skipped}</div>
                <div class="stat-label">跳过</div>
            </div>
            <div class="stat-item">
                <div class="stat-value" style="font-size: 28px;">{pass_rate:.1f}%</div>
                <div class="stat-label">通过率</div>
            </div>
        </div>
    </div>

    <h3>📋 用例详情</h3>
    <table>
        <thead>
            <tr>
                <th>#</th>
                <th>用例名称</th>
                <th>状态</th>
                <th>耗时</th>
            </tr>
        </thead>
        <tbody>
            {exec_rows}
        </tbody>
    </table>

    <div class="footer">
        生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} |
        云萱 AI 工程平台自动生成
    </div>
</body>
</html>"""
        return html

    # ---- TestPlan 汇总报告 ----

    @staticmethod
    def generate_plan_report_html(
        plan: TestPlan,
        runs: list[TestRun],
    ) -> str:
        """生成 TestPlan 汇总报告（标准 HTML）。"""
        html_parts = [
            "<!DOCTYPE html>",
            "<html lang='zh-CN'><head><meta charset='UTF-8'>",
            f"<title>测试计划汇总 - {plan.name}</title>",
            "<style>"
            "body { font-family: -apple-system, sans-serif; margin: 20px; }",
            "table { width: 100%; border-collapse: collapse; margin: 20px 0; }",
            "th, td { padding: 10px; text-align: left; border-bottom: 1px solid #e2e8f0; }",
            "th { background: #f8fafc; }",
            "</style></head><body>",
            f"<h1>📋 测试计划汇总: {plan.name}</h1>",
            f"<p><strong>产品:</strong> {plan.product_name} | <strong>版本:</strong> {plan.product_version_name}</p>",
            f"<p><strong>用例总数:</strong> {plan.case_count}</p>",
            "<h2>📊 历史运行</h2>",
            "<table><thead><tr>",
            "<th>运行 ID</th><th>名称</th><th>构建</th><th>状态</th>",
            "</tr></thead><tbody>",
        ]

        for run in runs:
            html_parts.append(
                f"<tr><td>{run.id}</td><td>{run.summary}</td>"
                f"<td>{run.build_name}</td><td>{run.total_cases} cases</td></tr>"
            )

        html_parts.extend([
            "</tbody></table>",
            f"<p>生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>",
            "</body></html>",
        ])

        return "\n".join(html_parts)

    # ---- Confluence Storage Format ----

    @staticmethod
    def to_storage_format(html: str) -> str:
        """将简单 HTML 转换为 Confluence Storage Format。

        Confluence Storage Format 基于 XHTML，大部分简单标签可直接使用。
        这里做基本转换，确保兼容性。
        """
        # 简化：基本 HTML 标签在 Confluence 存储格式中兼容
        # 主要替换一些不兼容的标签和属性
        storage = html
        # <!DOCTYPE> 等声明去掉
        if "<!DOCTYPE" in storage or "<html" in storage:
            # 提取 body 内容
            import re
            body_match = re.search(r"<body[^>]*>(.*?)</body>", storage, re.DOTALL)
            if body_match:
                storage = body_match.group(1)

        return storage


# ============================================================
#  ReportSync 管理器
# ============================================================

class ReportSync:
    """报告同步器。

    生成测试报告并上传到 Confluence。
    """

    def __init__(
        self,
        confluence_client: ConfluenceClient | None = None,
        zentao_client: ZentaoClient | None = None,
        *,
        space_key: str = "",
        parent_page_id: str = "",
        enabled: bool = False,
        title_prefix: str = "",
        use_zentao: bool = False,
    ) -> None:
        settings = get_settings()
        conf_cfg = settings.integrations.confluence
        zentao_cfg = settings.integrations.zentao

        # ---- Confluence ----
        self._confluence = confluence_client
        self._space_key = space_key or conf_cfg.default_space
        self._parent_page_id = parent_page_id or conf_cfg.default_parent_page_id
        self._enabled = enabled if enabled else conf_cfg.enabled
        self._title_prefix = title_prefix or conf_cfg.report_title_prefix
        self._generator = ReportGenerator()

        # 如果没有传入 client，从配置创建
        if self._confluence is None:
            if conf_cfg.base_url and conf_cfg.username and conf_cfg.api_token:
                self._confluence = ConfluenceClient(
                    base_url=conf_cfg.base_url,
                    username=conf_cfg.username,
                    api_token=conf_cfg.api_token,
                    timeout=conf_cfg.timeout,
                    context_path=conf_cfg.context_path,
                )

        # ---- 禅道 ----
        self._use_zentao = use_zentao or zentao_cfg.enabled
        self._zentao = zentao_client
        self._zentao_cfg = zentao_cfg
        self._zentao_title_prefix = zentao_cfg.report_title_prefix or "[测试报告] "
        self._zentao_lib_id: int | None = None  # 禅道文档库 ID

        if self._use_zentao and self._zentao is None:
            if zentao_cfg.base_url and zentao_cfg.username and zentao_cfg.password:
                self._zentao = ZentaoClient(
                    base_url=zentao_cfg.base_url,
                    username=zentao_cfg.username,
                    password=zentao_cfg.password,
                    timeout=zentao_cfg.timeout,
                )

    def generate_run_report(
        self,
        run: TestRun,
        executions: list[TestExecution],
    ) -> str:
        """生成 TestRun 报告（HTML）。"""
        return self._generator.generate_run_report_html(run, executions)

    def generate_plan_report(
        self,
        plan: TestPlan,
        runs: list[TestRun],
    ) -> str:
        """生成 TestPlan 汇总报告（HTML）。"""
        return self._generator.generate_plan_report_html(plan, runs)

    def upload_report(
        self,
        title: str,
        html_content: str,
        *,
        space_key: str = "",
        parent_page_id: str = "",
        update_if_exists: bool = True,
    ) -> str:
        """上传报告到 Confluence。

        Args:
            title: 页面标题
            html_content: HTML 内容
            space_key: Space Key（不填用默认）
            parent_page_id: 父页面 ID
            update_if_exists: 标题存在则更新

        Returns:
            页面 URL
        """
        if not self._enabled or not self._confluence:
            logger.warning("Confluence 同步未启用，跳过上传")
            return ""

        space = space_key or self._space_key
        parent = parent_page_id or self._parent_page_id

        if not space:
            raise ConfluenceSyncError("未配置 Confluence Space Key")

        # 转换为 Storage Format
        storage_content = self._generator.to_storage_format(html_content)

        # 检查是否已存在
        if update_if_exists:
            existing = self._confluence.search_page(title, space_key=space)
            if existing:
                page_id = existing[0]["id"]
                self._confluence.update_page(page_id, title, storage_content)
                url = self._confluence.get_page_url(page_id)
                logger.info(f"Confluence 页面已更新: {title} ({url})")
                return url

        # 创建新页面
        result = self._confluence.create_page(
            space_key=space,
            title=title,
            body=storage_content,
            parent_id=parent or None,
        )
        page_id = result.get("id", "")
        url = self._confluence.get_page_url(page_id)
        logger.info(f"Confluence 页面已创建: {title} ({url})")
        return url

    def upload_run_report(
        self,
        run: TestRun,
        executions: list[TestExecution],
        *,
        space_key: str = "",
        parent_page_id: str = "",
    ) -> str:
        """生成并上传 TestRun 报告（Confluence）。"""
        html = self.generate_run_report(run, executions)
        title = f"{self._title_prefix}{run.summary}"
        return self.upload_report(title, html, space_key=space_key, parent_page_id=parent_page_id)

    # ---- 禅道报告上传 ----

    def upload_report_to_zentao(
        self,
        title: str,
        html_content: str,
        *,
        lib_id: int | str | None = None,
        product_id: int | str | None = None,
        project_id: int | str | None = None,
        keywords: str = "",
        summary: str = "",
    ) -> str:
        """上传报告到禅道文档库。

        Args:
            title: 文档标题
            html_content: HTML 内容
            lib_id: 文档库 ID（不填则用产品/项目默认文档库）
            product_id: 产品 ID（文档归属产品）
            project_id: 项目 ID（文档归属项目）
            keywords: 关键词
            summary: 摘要

        Returns:
            文档 URL
        """
        if not self._use_zentao or not self._zentao:
            logger.warning("禅道报告同步未启用，跳过上传")
            return ""

        # 确定文档库
        target_lib_id = None
        prod_id = None
        proj_id = None

        if product_id is not None:
            prod_id = int(product_id) if str(product_id).isdigit() else product_id
            if lib_id is None:
                libs = self._zentao.list_doc_libs(product_id=prod_id)
                if libs:
                    target_lib_id = libs[0].get("id")
        elif project_id is not None:
            proj_id = int(project_id) if str(project_id).isdigit() else project_id
            if lib_id is None:
                libs = self._zentao.list_doc_libs(project_id=proj_id)
                if libs:
                    target_lib_id = libs[0].get("id")

        if lib_id is not None:
            target_lib_id = int(lib_id) if str(lib_id).isdigit() else lib_id

        if target_lib_id is None:
            # 尝试使用配置中的默认产品
            if self._zentao_cfg.default_product:
                try:
                    default_prod = self._zentao_cfg.default_product
                    if not str(default_prod).isdigit():
                        # 按名称查
                        products = self._zentao.list_products()
                        for p in products:
                            if p.get("name") == default_prod:
                                prod_id = int(p["id"])
                                break
                    else:
                        prod_id = int(default_prod)

                    if prod_id:
                        libs = self._zentao.list_doc_libs(product_id=prod_id)
                        if libs:
                            target_lib_id = libs[0].get("id")
                except Exception as e:
                    logger.warning(f"获取禅道默认产品文档库失败: {e}")

        if target_lib_id is None:
            raise ZentaoError("无法确定禅道文档库，请指定 lib_id / product_id / project_id")

        # 创建文档
        result = self._zentao.create_doc(
            lib_id=target_lib_id,
            title=title,
            content=html_content,
            doc_type="html",
            keywords=keywords or "test-report,测试报告",
            summary=summary or title,
            product_id=prod_id,
            project_id=proj_id,
        )

        doc_id = result.get("id", "")
        url = self._zentao.get_doc_url(doc_id) if doc_id else ""
        logger.info(f"测试报告已上传到禅道: {title} ({url})")
        return url

    def upload_run_report_to_zentao(
        self,
        run: TestRun,
        executions: list[TestExecution],
        *,
        product_id: int | str | None = None,
        lib_id: int | str | None = None,
    ) -> str:
        """生成并上传 TestRun 报告到禅道。"""
        html = self.generate_run_report(run, executions)
        title = f"{self._zentao_title_prefix}{run.summary}"
        summary = f"TestRun {run.id}: {len(executions)} 个用例"
        return self.upload_report_to_zentao(
            title, html,
            product_id=product_id,
            lib_id=lib_id,
            summary=summary,
            keywords="test-report,自动化测试",
        )
