"""通用 Jira REST API 客户端。

基于 httpx，支持 Basic Auth (Atlassian Cloud 风格)。
提供 Issue、Project、User 等核心资源的 CRUD 操作。

API 文档: https://developer.atlassian.com/cloud/jira/platform/rest/v3/
"""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx

from app.exceptions import PlatformBaseError, ErrorCode
from app.logging_config import get_logger

logger = get_logger(__name__)


class JiraError(PlatformBaseError):
    """Jira 集成错误。"""
    code = ErrorCode.TOOL_EXECUTION_ERROR
    message = "Jira 集成错误"


# 可重试的错误类型
_RETRYABLE_EXCEPTIONS = (
    httpx.ReadError,
    httpx.WriteError,
    httpx.ConnectError,
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError,
)

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


# ============================================================
#  Jira 客户端
# ============================================================

class JiraClient:
    """Jira REST API 客户端（Atlassian Cloud / Server 通用）。

    使用 Basic Auth：用户名（邮箱）+ API Token。
    支持重试机制应对网络波动（如 SSL EOF）。
    """

    # 标准 Issue Type 名称 → 多语言别名映射
    # 代码里统一用英文名，运行时自动匹配项目中的实际名称
    _ISSUE_TYPE_ALIASES: dict[str, list[str]] = {
        "Story": ["故事", "用户故事", "Story"],
        "Epic": ["长篇故事", "史诗", "Epic"],
        "Bug": ["缺陷", "Bug", "问题"],
        "Task": ["任务", "Task"],
        "Sub-task": ["Subtask", "子任务", "Sub-task"],
    }

    def __init__(
        self,
        base_url: str,
        username: str,
        api_token: str,
        *,
        timeout: float = 30.0,
        verify_ssl: bool = True,
        max_retries: int = 3,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._username = username
        self._api_token = api_token
        self._timeout = timeout
        self._verify_ssl = verify_ssl
        self._max_retries = max_retries
        self._client: httpx.Client | None = None
        self._current_user: dict[str, Any] | None = None
        # 按项目缓存 issue type 名称映射 (项目key -> {标准名: 实际名})
        self._issue_type_cache: dict[str, dict[str, str]] = {}

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            transport = httpx.HTTPTransport(
                verify=self._verify_ssl,
                retries=0,  # 自定义重试逻辑
            )
            self._client = httpx.Client(
                base_url=self._base_url,
                headers=self._auth_headers(),
                timeout=self._timeout,
                transport=transport,
            )
        return self._client

    @property
    def base_url(self) -> str:
        """Jira 实例 base URL。"""
        return self._base_url

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None

    def _auth_headers(self) -> dict[str, str]:
        """构造 Basic Auth header。"""
        if not self._username or not self._api_token:
            return {}
        token = base64.b64encode(
            f"{self._username}:{self._api_token}".encode()
        ).decode()
        return {
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _is_retryable(self, exc: Exception) -> bool:
        """判断异常是否可重试。"""
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in _RETRYABLE_STATUS
        if isinstance(exc, _RETRYABLE_EXCEPTIONS):
            return True
        msg = str(exc).lower()
        if any(kw in msg for kw in ("ssl", "eof", "handshake", "connection reset", "broken pipe")):
            return True
        return False

    def _request(self, method: str, path: str, **kwargs) -> Any:
        """统一请求封装（带重试）。"""
        last_exc: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                resp = self.client.request(method, path, **kwargs)

                if resp.status_code in _RETRYABLE_STATUS and attempt < self._max_retries:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Jira {method} {path} 返回 {resp.status_code}，"
                        f"{wait}s 后重试 ({attempt + 1}/{self._max_retries})"
                    )
                    time.sleep(wait)
                    continue

                resp.raise_for_status()

                if resp.content and resp.headers.get("content-type", "").startswith("application/json"):
                    return resp.json()
                return resp.content

            except httpx.HTTPStatusError as e:
                last_exc = e
                if e.response.status_code in _RETRYABLE_STATUS and attempt < self._max_retries:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Jira {method} {path} 失败 ({e.response.status_code})，"
                        f"{wait}s 后重试 ({attempt + 1}/{self._max_retries})"
                    )
                    time.sleep(wait)
                    continue
                detail = e.response.text[:500] if e.response.text else ""
                raise JiraError(
                    f"Jira API {method} {path} 失败: {e.response.status_code} - {detail}",
                    details={"status": e.response.status_code, "path": path},
                ) from e

            except Exception as e:
                last_exc = e
                if self._is_retryable(e) and attempt < self._max_retries:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Jira {method} {path} 异常 ({type(e).__name__}: {e})，"
                        f"{wait}s 后重试 ({attempt + 1}/{self._max_retries})"
                    )
                    self.close()
                    time.sleep(wait)
                    continue
                raise JiraError(
                    f"Jira 请求失败: {e}",
                    details={"path": path},
                ) from e

        raise JiraError(
            f"Jira 请求失败（重试 {self._max_retries} 次后仍然失败）",
            details={"path": path, "last_error": str(last_exc)} if last_exc else {"path": path},
        )

    # ---- 用户 ----

    def get_current_user(self) -> dict[str, Any]:
        """获取当前登录用户信息。"""
        if self._current_user is None:
            self._current_user = self._request("GET", "/rest/api/3/myself")
        return self._current_user

    @property
    def account_id(self) -> str:
        """当前用户的 accountId。"""
        return self.get_current_user().get("accountId", "")

    # ---- 项目 ----

    def list_projects(self) -> list[dict[str, Any]]:
        """列出所有项目。"""
        return self._request("GET", "/rest/api/3/project")

    def get_project(self, project_key: str) -> dict[str, Any]:
        """获取项目详情。"""
        return self._request("GET", f"/rest/api/3/project/{project_key}")

    # ---- Issue Type ----

    def list_issue_types(self, project_key: str | None = None) -> list[dict[str, Any]]:
        """获取 Issue Type 列表。

        Args:
            project_key: 如果指定，返回该项目可用的 issue type
        """
        if project_key:
            # 使用 createmeta 获取项目实际可用的 issue type
            data = self._request(
                "GET",
                "/rest/api/3/issue/createmeta",
                params={"projectKeys": project_key},
            )
            projects = data.get("projects", [])
            if projects:
                return projects[0].get("issuetypes", [])
            return []
        return self._request("GET", "/rest/api/3/issuetype")

    def resolve_issue_type(self, project_key: str, type_name: str) -> str:
        """解析 Issue Type 名称（支持中英文别名）。

        代码里统一用英文名称（Story, Bug, Task 等），
        实际调用时自动匹配项目中的实际名称（如"故事"、"缺陷"等）。

        Args:
            project_key: 项目 Key
            type_name: 标准名称（如 "Story"）或任意别名

        Returns:
            项目中实际的 Issue Type 名称
        """
        # 先查缓存
        if project_key not in self._issue_type_cache:
            self._load_issue_type_cache(project_key)

        cache = self._issue_type_cache.get(project_key, {})

        # 精确匹配标准名
        if type_name in cache:
            return cache[type_name]

        # 模糊匹配别名
        type_lower = type_name.lower()
        for std_name, actual_name in cache.items():
            aliases = self._ISSUE_TYPE_ALIASES.get(std_name, [std_name])
            for alias in aliases:
                if alias.lower() == type_lower:
                    return actual_name

        # 没找到，原样返回（让 Jira API 去报错）
        return type_name

    def _load_issue_type_cache(self, project_key: str) -> None:
        """加载项目的 Issue Type 名称缓存。"""
        try:
            types = self.list_issue_types(project_key)
            cache: dict[str, str] = {}
            for t in types:
                actual_name = t.get("name", "")
                # 尝试匹配到标准名称
                matched = False
                for std_name, aliases in self._ISSUE_TYPE_ALIASES.items():
                    for alias in aliases:
                        if alias.lower() == actual_name.lower():
                            cache[std_name] = actual_name
                            matched = True
                            break
                    if matched:
                        break
                # 没匹配到标准名，也存一份原名映射
                if actual_name not in cache.values():
                    cache[actual_name] = actual_name
            self._issue_type_cache[project_key] = cache
        except Exception as e:
            logger.warning(f"加载项目 {project_key} 的 Issue Type 缓存失败: {e}")
            self._issue_type_cache[project_key] = {}

    # ---- Issue 操作 ----

    def create_issue(
        self,
        project_key: str,
        summary: str,
        description: str = "",
        issue_type: str = "Story",
        priority: str = "Medium",
        labels: list[str] | None = None,
        assignee_id: str | None = None,
        parent_key: str | None = None,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """创建 Issue。

        Args:
            project_key: 项目 Key
            summary: 标题
            description: 描述（纯文本，自动转换为 ADF）
            issue_type: Issue 类型 (Story, Task, Bug, Sub-task, Epic 等)
            priority: 优先级
            labels: 标签列表
            assignee_id: 指派给的用户 accountId
            parent_key: 父 Issue Key（创建子任务时用）
            extra_fields: 额外字段

        Returns:
            包含 id, key, self 的 dict
        """
        # 解析 issue type 名称（支持中英文别名）
        resolved_type = self.resolve_issue_type(project_key, issue_type)

        fields: dict[str, Any] = {
            "project": {"key": project_key},
            "summary": summary,
            "description": _text_to_adf(description),
            "issuetype": {"name": resolved_type},
            "priority": {"name": priority},
        }

        if labels:
            fields["labels"] = labels

        if assignee_id:
            fields["assignee"] = {"id": assignee_id}

        if parent_key:
            fields["parent"] = {"key": parent_key}

        if extra_fields:
            fields.update(extra_fields)

        data = self._request("POST", "/rest/api/3/issue", json={"fields": fields})
        logger.info(f"Jira Issue 创建成功: {data.get('key')} ({issue_type})")
        return data

    def create_subtask(
        self,
        project_key: str,
        parent_key: str,
        summary: str,
        description: str = "",
        priority: str = "Medium",
        labels: list[str] | None = None,
        assignee_id: str | None = None,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """创建子任务（Sub-task）。"""
        return self.create_issue(
            project_key=project_key,
            summary=summary,
            description=description,
            issue_type="Sub-task",
            priority=priority,
            labels=labels,
            assignee_id=assignee_id,
            parent_key=parent_key,
            extra_fields=extra_fields,
        )

    def get_issue(self, issue_key: str, fields: str = "*all") -> dict[str, Any]:
        """获取 Issue 详情。"""
        return self._request(
            "GET",
            f"/rest/api/3/issue/{issue_key}",
            params={"fields": fields},
        )

    def get_issue_status(self, issue_key: str) -> str:
        """获取 Issue 状态名称。"""
        data = self.get_issue(issue_key, fields="status")
        return data.get("fields", {}).get("status", {}).get("name", "Unknown")

    def update_issue(
        self,
        issue_key: str,
        fields: dict[str, Any] | None = None,
        description: str | None = None,
        summary: str | None = None,
        assignee_id: str | None = None,
        priority: str | None = None,
        labels: list[str] | None = None,
    ) -> bool:
        """更新 Issue 字段。"""
        update_fields: dict[str, Any] = {}
        if fields:
            update_fields.update(fields)
        if description is not None:
            update_fields["description"] = _text_to_adf(description)
        if summary is not None:
            update_fields["summary"] = summary
        if assignee_id is not None:
            update_fields["assignee"] = {"id": assignee_id}
        if priority is not None:
            update_fields["priority"] = {"name": priority}
        if labels is not None:
            update_fields["labels"] = labels

        if not update_fields:
            return False

        self._request("PUT", f"/rest/api/3/issue/{issue_key}", json={"fields": update_fields})
        logger.info(f"Jira Issue {issue_key} 更新成功")
        return True

    def delete_issue(self, issue_key: str) -> bool:
        """删除 Issue。"""
        try:
            self._request("DELETE", f"/rest/api/3/issue/{issue_key}")
            logger.info(f"Jira Issue {issue_key} 已删除")
            return True
        except JiraError:
            return False

    def transition_issue(self, issue_key: str, transition_name: str) -> bool:
        """将 Issue 流转到指定状态。

        Args:
            issue_key: Issue Key（如 AN-123）
            transition_name: 目标状态名称（如 "To Do", "In Progress", "Done"）

        Returns:
            是否成功
        """
        try:
            # 1. 获取可用的 transition
            resp = self._request(
                "GET",
                f"/rest/api/3/issue/{issue_key}/transitions",
            )
            transitions = resp.get("transitions", [])

            # 找到目标 transition
            target = None
            for t in transitions:
                if t["name"].lower() == transition_name.lower():
                    target = t
                    break

            if not target:
                available = [t["name"] for t in transitions]
                logger.warning(
                    f"未找到 transition '{transition_name}'，可用: {available}"
                )
                return False

            # 2. 执行 transition
            self._request(
                "POST",
                f"/rest/api/3/issue/{issue_key}/transitions",
                json={"transition": {"id": target["id"]}},
            )
            logger.info(f"Issue {issue_key} 流转到 '{transition_name}'")
            return True

        except Exception as e:
            logger.warning(f"流转 Issue {issue_key} 失败: {e}")
            return False

    def add_comment(self, issue_key: str, comment: str) -> bool:
        """给 Issue 添加评论。"""
        try:
            payload = {"body": _text_to_adf(comment)}
            self._request("POST", f"/rest/api/3/issue/{issue_key}/comment", json=payload)
            return True
        except Exception as e:
            logger.warning(f"添加评论失败: {e}")
            return False

    def search_issues(self, jql: str, max_results: int = 50, fields: str = "*all") -> list[dict]:
        """JQL 搜索 Issue。"""
        try:
            # 新版 Jira Cloud 使用 /search/jql 端点
            payload = {"jql": jql, "maxResults": max_results}
            if fields and fields != "*all":
                payload["fields"] = fields.split(",") if isinstance(fields, str) else fields

            data = self._request(
                "POST",
                "/rest/api/3/search/jql",
                json=payload,
            )
            return data.get("issues", [])
        except JiraError as e:
            # 如果新版 API 不可用，回退到旧版
            if "410" in str(e) or "已被移除" in str(e):
                try:
                    data = self._request(
                        "POST",
                        "/rest/api/3/search",
                        json={"jql": jql, "maxResults": max_results, "fields": fields},
                    )
                    return data.get("issues", [])
                except Exception as e2:
                    logger.warning(f"搜索 Issue 失败(旧API): {e2}")
                    return []
            logger.warning(f"搜索 Issue 失败: {e}")
            return []
        except Exception as e:
            logger.warning(f"搜索 Issue 失败: {e}")
            return []

    def list_issue_transitions(self, issue_key: str) -> list[dict[str, Any]]:
        """列出 Issue 可用的状态流转。"""
        try:
            data = self._request("GET", f"/rest/api/3/issue/{issue_key}/transitions")
            return data.get("transitions", [])
        except Exception:
            return []

    # ---- Epic 操作 ----

    def create_epic(
        self,
        project_key: str,
        summary: str,
        description: str = "",
        epic_name: str = "",
        priority: str = "Medium",
        labels: list[str] | None = None,
        assignee_id: str | None = None,
    ) -> dict[str, Any]:
        """创建 Epic。

        注意：Jira Cloud 的 Epic name 字段可能是 customfield_12345，
        这里先尝试标准字段，如果失败再用 Epic issue type。
        """
        extra_fields = {}
        if epic_name:
            # Jira Cloud 的 Epic Name 是自定义字段，需要动态查找
            extra_fields = self._build_epic_fields(epic_name)

        return self.create_issue(
            project_key=project_key,
            summary=summary,
            description=description,
            issue_type="Epic",
            priority=priority,
            labels=labels,
            assignee_id=assignee_id,
            extra_fields=extra_fields if extra_fields else None,
        )

    def _build_epic_fields(self, epic_name: str) -> dict[str, Any]:
        """构建 Epic 相关字段（动态查找 Epic Name 自定义字段）。"""
        try:
            # 尝试查找 Epic Name 自定义字段
            fields = self._request("GET", "/rest/api/3/field")
            for f in fields:
                name = f.get("name", "")
                if name.lower() in ("epic name", "epic name") and f.get("custom"):
                    return {f["id"]: epic_name}
        except Exception:
            pass
        return {}

    def add_to_epic(self, epic_key: str, issue_keys: list[str]) -> bool:
        """将 Issue 添加到 Epic。"""
        try:
            # Jira Cloud 使用 /rest/agile/1.0/epic/{epicIdOrKey}/issue
            self._request(
                "POST",
                f"/rest/agile/1.0/epic/{epic_key}/issue",
                json={"issues": issue_keys},
            )
            logger.info(f"已将 {len(issue_keys)} 个 Issue 添加到 Epic {epic_key}")
            return True
        except JiraError:
            # 回退：用 parent 字段关联（如果项目配置了 Epic Link 自定义字段）
            logger.warning(f"Agile API 添加到 Epic 失败，尝试使用 Epic Link 字段")
            return False

    # ---- 子任务操作 ----

    def list_subtasks(self, parent_key: str) -> list[dict[str, Any]]:
        """列出 Issue 的所有子任务。"""
        data = self.get_issue(parent_key, fields="subtasks")
        return data.get("fields", {}).get("subtasks", [])


# ============================================================
#  工具函数
# ============================================================

def _text_to_adf(text: str) -> dict[str, Any]:
    """将纯文本转换为 Atlassian Document Format (ADF)。"""
    if not text:
        return {
            "type": "doc",
            "version": 1,
            "content": [{"type": "paragraph", "content": []}],
        }

    # 按行分割，每行一个 paragraph
    paragraphs = []
    for line in text.split("\n"):
        paragraphs.append({
            "type": "paragraph",
            "content": [{"type": "text", "text": line}] if line else [],
        })

    return {
        "type": "doc",
        "version": 1,
        "content": paragraphs,
    }
