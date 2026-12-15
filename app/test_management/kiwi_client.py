"""Kiwi TCMS API 客户端封装。

使用 Python 标准库 xmlrpc.client，减少外部依赖。
懒加载连接，首次调用时才建立连接。

Kiwi TCMS RPC API 文档:
  https://kiwitcms.readthedocs.io/en/latest/modules/tcms.rpc.api.html
"""

from __future__ import annotations

import xmlrpc.client
from typing import Any
from urllib.parse import urljoin

from app.config import KiwiConfig
from app.exceptions import PlatformBaseError, ErrorCode
from app.logging_config import get_logger

logger = get_logger(__name__)


class KiwiTCMSError(PlatformBaseError):
    """Kiwi TCMS 错误。"""
    code = ErrorCode.TOOL_EXECUTION_ERROR
    message = "Kiwi TCMS API 错误"


class KiwiTCMSClient:
    """Kiwi TCMS XML-RPC 客户端。

    封装 Kiwi TCMS 的 XML-RPC API，提供统一的调用接口。
    懒加载：首次调用时才建立连接。
    """

    def __init__(self, config: KiwiConfig | None = None) -> None:
        self._config = config
        self._proxy: xmlrpc.client.ServerProxy | None = None
        self._connected = False

    # ---- 连接管理 ----

    def _ensure_connected(self) -> xmlrpc.client.ServerProxy:
        """确保已连接（懒加载）。"""
        if self._proxy is not None and self._connected:
            return self._proxy

        if self._config is None:
            from app.config import get_settings
            self._config = get_settings().test_management.kiwi

        # 构建 XML-RPC URL
        base_url = self._config.url.rstrip("/")
        rpc_url = f"{base_url}/xml-rpc/"

        logger.debug(f"连接 Kiwi TCMS: {base_url}")

        try:
            # 带 Session 认证的 Transport
            transport = _SessionTransport(
                self._config.username,
                self._config.password,
                rpc_url=rpc_url,
                use_ssl=self._config.use_ssl,
            )
            self._proxy = xmlrpc.client.ServerProxy(
                rpc_url,
                transport=transport,
                allow_none=True,
                use_datetime=True,
            )
            self._connected = True
            logger.debug("Kiwi TCMS 连接成功")
            return self._proxy
        except Exception as e:
            raise KiwiTCMSError(
                f"连接 Kiwi TCMS 失败: {e}",
                details={"url": base_url, "username": self._config.username},
            ) from e

    @property
    def rpc(self) -> xmlrpc.client.ServerProxy:
        """获取 RPC 代理。"""
        return self._ensure_connected()

    # ---- 通用调用 ----

    def call(self, method: str, *args) -> Any:
        """调用 RPC 方法。

        Args:
            method: 方法名，如 "TestCase.filter"
            *args: 方法参数

        Returns:
            RPC 调用结果
        """
        try:
            parts = method.split(".")
            obj = self.rpc
            for part in parts:
                obj = getattr(obj, part)
            result = obj(*args)
            logger.debug(f"Kiwi RPC {method}() 成功")
            return result
        except xmlrpc.client.Fault as e:
            logger.error(f"Kiwi RPC {method}() 失败: {e.faultString}")
            raise KiwiTCMSError(
                f"RPC 调用失败: {e.faultString}",
                details={"method": method, "fault_code": e.faultCode},
            ) from e
        except Exception as e:
            logger.error(f"Kiwi RPC {method}() 异常: {e}")
            raise KiwiTCMSError(
                f"RPC 调用异常: {e}",
                details={"method": method},
            ) from e

    # ---- 便捷方法：Product ----

    def filter_products(self, query: dict[str, Any] | None = None) -> list[dict]:
        """查询产品。"""
        return self.call("Product.filter", query or {})

    def create_product(self, values: dict[str, Any]) -> dict:
        """创建产品。"""
        return self.call("Product.create", values)

    # ---- 便捷方法：Version ----

    def filter_versions(self, query: dict[str, Any]) -> list[dict]:
        """查询产品版本。"""
        return self.call("Version.filter", query)

    def create_version(self, values: dict[str, Any]) -> dict:
        """创建版本。"""
        return self.call("Version.create", values)

    # ---- 便捷方法：Build ----

    def filter_builds(self, query: dict[str, Any]) -> list[dict]:
        """查询构建。"""
        return self.call("Build.filter", query)

    def create_build(self, values: dict[str, Any]) -> dict:
        """创建构建。"""
        return self.call("Build.create", values)

    # ---- 便捷方法：Category ----

    def filter_categories(self, query: dict[str, Any]) -> list[dict]:
        """查询用例分类。"""
        return self.call("Category.filter", query)

    def create_category(self, values: dict[str, Any]) -> dict:
        """创建分类。"""
        return self.call("Category.create", values)

    # ---- 便捷方法：Component ----

    def filter_components(self, query: dict[str, Any]) -> list[dict]:
        """查询组件。"""
        return self.call("Component.filter", query)

    # ---- 便捷方法：TestCase ----

    def filter_testcases(self, query: dict[str, Any]) -> list[dict]:
        """查询测试用例。"""
        return self.call("TestCase.filter", query)

    def create_testcase(self, values: dict[str, Any]) -> dict:
        """创建测试用例。"""
        return self.call("TestCase.create", values)

    def update_testcase(self, case_id: int, values: dict[str, Any]) -> dict:
        """更新测试用例。"""
        return self.call("TestCase.update", case_id, values)

    def add_case_tag(self, case_id: int, tag: str) -> None:
        """添加标签。"""
        self.call("TestCase.add_tag", case_id, tag)

    def add_case_comment(self, case_id: int, comment: str) -> None:
        """添加评论。"""
        self.call("TestCase.add_comment", case_id, comment)

    # ---- 便捷方法：TestPlan ----

    def filter_testplans(self, query: dict[str, Any]) -> list[dict]:
        """查询测试计划。"""
        return self.call("TestPlan.filter", query)

    def create_testplan(self, values: dict[str, Any]) -> dict:
        """创建测试计划。"""
        return self.call("TestPlan.create", values)

    def update_testplan(self, plan_id: int, values: dict[str, Any]) -> dict:
        """更新测试计划。"""
        return self.call("TestPlan.update", plan_id, values)

    def add_plan_case(self, plan_id: int, case_id: int) -> None:
        """向计划添加用例。"""
        self.call("TestPlan.add_case", plan_id, case_id)

    def remove_plan_case(self, plan_id: int, case_id: int) -> None:
        """从计划移除用例。"""
        self.call("TestPlan.remove_case", plan_id, case_id)

    # ---- 便捷方法：TestRun ----

    def filter_testruns(self, query: dict[str, Any]) -> list[dict]:
        """查询测试运行。"""
        return self.call("TestRun.filter", query)

    def create_testrun(self, values: dict[str, Any]) -> dict:
        """创建测试运行。"""
        return self.call("TestRun.create", values)

    def update_testrun(self, run_id: int, values: dict[str, Any]) -> dict:
        """更新测试运行。"""
        return self.call("TestRun.update", run_id, values)

    def add_run_case(self, run_id: int, case_id: int) -> list[dict]:
        """向运行添加用例（返回 TestExecution 列表）。"""
        return self.call("TestRun.add_case", run_id, case_id)

    # ---- 便捷方法：TestExecution ----

    def filter_executions(self, query: dict[str, Any]) -> list[dict]:
        """查询执行记录。"""
        return self.call("TestExecution.filter", query)

    def update_execution(self, execution_id: int, values: dict[str, Any]) -> dict:
        """更新执行记录。"""
        return self.call("TestExecution.update", execution_id, values)

    def add_execution_comment(self, execution_id: int, comment: str) -> None:
        """添加执行评论。"""
        self.call("TestExecution.add_comment", execution_id, comment)

    # ---- 便捷方法：Bug ----

    def filter_bugs(self, query: dict[str, Any]) -> list[dict]:
        """查询 Bug。"""
        try:
            return self.call("Bug.filter", query)
        except KiwiTCMSError:
            # 旧版本可能没有 Bug RPC API
            logger.warning("Bug.filter 不可用（Kiwi 版本可能 < 15.3）")
            return []

    def create_bug(self, values: dict[str, Any]) -> dict:
        """创建 Bug。"""
        return self.call("Bug.create", values)

    def add_bug_execution(self, bug_id: int, execution_id: int) -> None:
        """关联 Bug 和 TestExecution。"""
        self.call("Bug.add_execution", bug_id, execution_id)

    # ---- 状态值查询 ----

    def _ensure_config(self) -> Any:
        """确保 _config 已加载（懒加载）。"""
        if self._config is None:
            from app.config import get_settings
            self._config = get_settings().test_management.kiwi
        return self._config

    def get_status_map(self) -> dict[str, int]:
        """获取测试执行状态 ID 映射。

        不同 Kiwi 实例状态 ID 可能不同，动态查询。
        查询失败时退回配置中的默认值。
        """
        try:
            statuses = self.call("TestExecutionStatus.filter", {})
            return {s["name"].lower(): s["id"] for s in statuses}
        except Exception:
            cfg = self._ensure_config()
            logger.warning("无法获取状态映射，使用配置中的默认值")
            return dict(cfg.status_map)

    def get_case_status_map(self) -> dict[str, int]:
        """获取用例状态 ID 映射。"""
        try:
            statuses = self.call("TestCaseStatus.filter", {})
            return {s["name"].lower(): s["id"] for s in statuses}
        except Exception:
            cfg = self._ensure_config()
            return dict(cfg.case_status_map)

    def get_priority_map(self) -> dict[str, int]:
        """获取优先级 ID 映射。"""
        try:
            priorities = self.call("Priority.filter", {})
            return {p["value"].lower(): p["id"] for p in priorities}
        except Exception:
            cfg = self._ensure_config()
            return dict(cfg.priority_map)


# ============================================================
#  Session 认证 Transport（Kiwi TCMS 推荐方式）
# ============================================================

class _SessionTransport(xmlrpc.client.Transport):
    """基于 Session 的 XML-RPC Transport。

    Kiwi TCMS 使用 Django session 认证：
    1. 调用 Auth.login(username, password) 获取 session cookie
    2. 后续请求携带 session cookie
    """

    def __init__(
        self,
        username: str,
        password: str,
        *,
        rpc_url: str = "",
        use_ssl: bool = False,
    ) -> None:
        super().__init__()
        self._username = username
        self._password = password
        self._rpc_url = rpc_url
        self._use_ssl = use_ssl
        self._cookies: dict[str, str] = {}
        self._logged_in = False
        self._last_host: str | None = None
        self._last_handler: str | None = None

    # ---- SSL support ----

    def make_connection(self, host):
        """创建 HTTP/HTTPS 连接。"""
        if self._use_ssl:
            import http.client
            import urllib.parse
            h = urllib.parse.urlparse(f"https://{host}")
            return http.client.HTTPSConnection(h.netloc)
        return super().make_connection(host)

    # ---- Session login ----

    def _do_login(self, host, handler):
        """执行 Auth.login 获取 session cookie。"""
        import http.client

        if self._use_ssl:
            conn = http.client.HTTPSConnection(host)
        else:
            conn = http.client.HTTPConnection(host)

        login_body = (
            '<?xml version="1.0"?>'
            "<methodCall>"
            "<methodName>Auth.login</methodName>"
            "<params>"
            f"<param><value>{self._username}</value></param>"
            f"<param><value>{self._password}</value></param>"
            "</params>"
            "</methodCall>"
        )

        conn.request(
            "POST", handler, login_body,
            {"Content-Type": "text/xml", "User-Agent": self.user_agent},
        )
        response = conn.getresponse()
        response.read()  # consume body

        # 提取 cookie
        self._parse_cookies(response.getheaders())

        conn.close()
        self._logged_in = bool(self._cookies.get("sessionid"))

        if not self._logged_in:
            raise KiwiTCMSError(
                "Kiwi TCMS 登录失败（未获取到 session）",
                details={"username": self._username},
            )

        logger.debug("Kiwi TCMS session 登录成功")

    def _parse_cookies(self, headers):
        """从响应头提取 Set-Cookie。"""
        for header, value in headers:
            if header.lower() == "set-cookie":
                # 简单解析：第一个 name=value 对
                cookie_part = value.split(";")[0].strip()
                if "=" in cookie_part:
                    name, val = cookie_part.split("=", 1)
                    self._cookies[name] = val

    # ---- Override send_headers to inject Cookie ----

    def send_headers(self, connection, headers):
        """发送请求头（添加 Cookie）。"""
        if self._cookies:
            cookie_str = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
            headers.append(("Cookie", cookie_str))
        super().send_headers(connection, headers)

    # ---- Override single_request for login + re-login ----

    def single_request(self, host, handler, request_body, verbose=False):
        """发起单次请求（首次自动登录，403 自动重登）。"""
        self._last_host = host
        self._last_handler = handler

        # 首次请求前登录
        if not self._logged_in:
            self._do_login(host, handler)

        try:
            result = super().single_request(host, handler, request_body, verbose)
            return result
        except xmlrpc.client.ProtocolError as e:
            # 403 → session 过期，重新登录一次再试
            if e.errcode == 403 and self._logged_in:
                logger.warning("Session 可能过期，尝试重新登录...")
                self._logged_in = False
                self.close()
                self._do_login(host, handler)
                return super().single_request(host, handler, request_body, verbose)
            raise
