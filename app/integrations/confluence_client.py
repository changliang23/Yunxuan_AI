"""通用 Confluence REST API 客户端。

基于 httpx，支持 Basic Auth (Atlassian Cloud 风格)。
提供 Page、Space、Content 等核心资源的 CRUD 操作。

API 文档: https://developer.atlassian.com/cloud/confluence/rest/v2/intro/
"""

from __future__ import annotations

import base64
import re
import time
from typing import Any

import httpx

from app.exceptions import PlatformBaseError, ErrorCode
from app.logging_config import get_logger

logger = get_logger(__name__)


class ConfluenceError(PlatformBaseError):
    """Confluence 集成错误。"""
    code = ErrorCode.TOOL_EXECUTION_ERROR
    message = "Confluence 集成错误"


# 可重试的错误类型：SSL EOF、连接超时、网络错误等
_RETRYABLE_EXCEPTIONS = (
    httpx.ReadError,
    httpx.WriteError,
    httpx.ConnectError,
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError,
)

# 可重试的 HTTP 状态码
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


# ============================================================
#  Confluence 客户端
# ============================================================

class ConfluenceClient:
    """Confluence REST API 客户端（Atlassian Cloud / Server 通用）。

    使用 Basic Auth：用户名（邮箱）+ API Token。
    同时支持 v1 和 v2 API。
    """

    def __init__(
        self,
        base_url: str,
        username: str,
        api_token: str,
        *,
        timeout: float = 30.0,
        context_path: str = "/wiki",
        verify_ssl: bool = True,
        max_retries: int = 3,
    ) -> None:
        # 规范化 base_url：确保包含 context_path
        url = base_url.rstrip("/")
        if context_path and context_path not in url:
            url = f"{url}{context_path}"
        self._base_url = url
        self._username = username
        self._api_token = api_token
        self._timeout = timeout
        self._context_path = context_path
        self._verify_ssl = verify_ssl
        self._max_retries = max_retries
        self._client: httpx.Client | None = None
        self._current_user: dict[str, Any] | None = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            transport = httpx.HTTPTransport(
                verify=self._verify_ssl,
                retries=0,  # 我们自己实现重试逻辑，更细粒度控制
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
        """Confluence 实例 base URL。"""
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
        # SSL EOF 等错误可能包装在其他异常里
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

                # 检查 HTTP 状态码
                if resp.status_code in _RETRYABLE_STATUS and attempt < self._max_retries:
                    wait = 2 ** attempt  # 指数退避：1s, 2s, 4s
                    logger.warning(
                        f"Confluence {method} {path} 返回 {resp.status_code}，"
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
                        f"Confluence {method} {path} 失败 ({e.response.status_code})，"
                        f"{wait}s 后重试 ({attempt + 1}/{self._max_retries})"
                    )
                    time.sleep(wait)
                    continue
                # 不可重试的 HTTP 错误
                detail = e.response.text[:500] if e.response.text else ""
                raise ConfluenceError(
                    f"Confluence API {method} {path} 失败: {e.response.status_code} - {detail}",
                    details={"status": e.response.status_code, "path": path},
                ) from e

            except Exception as e:
                last_exc = e
                if self._is_retryable(e) and attempt < self._max_retries:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Confluence {method} {path} 异常 ({type(e).__name__}: {e})，"
                        f"{wait}s 后重试 ({attempt + 1}/{self._max_retries})"
                    )
                    # 关闭客户端，重新建立连接（解决 SSL EOF 问题）
                    self.close()
                    time.sleep(wait)
                    continue
                # 不可重试或重试耗尽
                raise ConfluenceError(
                    f"Confluence 请求失败: {e}",
                    details={"path": path},
                ) from e

        # 理论上不会走到这里，防御性代码
        raise ConfluenceError(
            f"Confluence 请求失败（重试 {self._max_retries} 次后仍然失败）",
            details={"path": path, "last_error": str(last_exc)} if last_exc else {"path": path},
        )

    # ---- 用户 ----

    def get_current_user(self) -> dict[str, Any]:
        """获取当前登录用户信息。"""
        if self._current_user is None:
            self._current_user = self._request("GET", "/rest/api/user/current")
        return self._current_user

    # ---- Space ----

    def list_spaces(self, limit: int = 25, start: int = 0) -> list[dict[str, Any]]:
        """列出所有 Space。"""
        data = self._request(
            "GET",
            "/rest/api/space",
            params={"limit": limit, "start": start},
        )
        return data.get("results", [])

    def get_space(self, space_key: str) -> dict[str, Any]:
        """获取 Space 详情。"""
        return self._request("GET", f"/rest/api/space/{space_key}")

    # ---- Page CRUD ----

    def create_page(
        self,
        space_key: str,
        title: str,
        body: str = "",
        parent_id: str | None = None,
        content_type: str = "storage",
    ) -> dict[str, Any]:
        """创建页面。

        Args:
            space_key: Space Key
            title: 页面标题
            body: 页面内容（默认 Storage Format，即 XHTML）
            parent_id: 父页面 ID（可选）
            content_type: 内容格式: storage / editor / wiki

        Returns:
            包含 id, title, _links 等字段的 dict
        """
        payload: dict[str, Any] = {
            "type": "page",
            "title": title,
            "space": {"key": space_key},
            "body": {
                content_type: {
                    "value": body,
                    "representation": content_type,
                }
            },
        }

        if parent_id:
            payload["ancestors"] = [{"id": parent_id}]

        data = self._request("POST", "/rest/api/content", json=payload)
        logger.info(f"Confluence 页面创建成功: {title} (id={data.get('id')})")
        return data

    def get_page(self, page_id: str, expand: str = "body.storage,version") -> dict[str, Any]:
        """获取页面详情。"""
        return self._request(
            "GET",
            f"/rest/api/content/{page_id}",
            params={"expand": expand},
        )

    def get_page_content(self, page_id: str) -> str:
        """获取页面的 Storage Format 内容。"""
        data = self.get_page(page_id, expand="body.storage")
        body = data.get("body", {}).get("storage", {}).get("value", "")
        return body

    def update_page(
        self,
        page_id: str,
        title: str,
        body: str,
        content_type: str = "storage",
        version_comment: str = "",
    ) -> dict[str, Any]:
        """更新页面。

        自动获取当前版本号并 +1。
        """
        # 获取当前版本
        current = self.get_page(page_id, expand="version")
        current_version = current.get("version", {}).get("number", 1)
        current_title = current.get("title", title)

        payload = {
            "version": {
                "number": current_version + 1,
                "message": version_comment or "Updated by Yunxuan AI Platform",
            },
            "title": title or current_title,
            "type": "page",
            "body": {
                content_type: {
                    "value": body,
                    "representation": content_type,
                }
            },
        }

        data = self._request(
            "PUT",
            f"/rest/api/content/{page_id}",
            json=payload,
        )
        logger.info(f"Confluence 页面更新成功: {title} (id={page_id})")
        return data

    def create_or_update_page(
        self,
        space_key: str,
        title: str,
        body: str,
        parent_id: str | None = None,
        content_type: str = "storage",
        version_comment: str = "",
    ) -> dict[str, Any]:
        """创建或更新页面（按标题查找，不存在则创建）。"""
        existing = self.search_page(title, space_key=space_key)
        if existing:
            page_id = existing[0]["id"]
            return self.update_page(
                page_id, title, body, content_type, version_comment
            )
        return self.create_page(space_key, title, body, parent_id, content_type)

    def delete_page(self, page_id: str) -> bool:
        """删除页面。"""
        try:
            self._request("DELETE", f"/rest/api/content/{page_id}")
            logger.info(f"Confluence 页面已删除: id={page_id}")
            return True
        except ConfluenceError:
            return False

    def search_page(
        self,
        title: str,
        space_key: str = "",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """按标题搜索页面。"""
        try:
            params = {
                "title": title,
                "expand": "version",
                "limit": limit,
            }
            if space_key:
                params["spaceKey"] = space_key

            data = self._request(
                "GET",
                "/rest/api/content",
                params=params,
            )
            return data.get("results", [])
        except Exception as e:
            logger.warning(f"搜索 Confluence 页面失败: {e}")
            return []

    def list_pages(
        self,
        space_key: str,
        parent_id: str | None = None,
        limit: int = 25,
        start: int = 0,
    ) -> list[dict[str, Any]]:
        """列出 Space 下的页面（或指定父页面的子页面）。"""
        try:
            if parent_id:
                data = self._request(
                    "GET",
                    f"/rest/api/content/{parent_id}/child/page",
                    params={"limit": limit, "start": start},
                )
            else:
                data = self._request(
                    "GET",
                    "/rest/api/content",
                    params={
                        "spaceKey": space_key,
                        "type": "page",
                        "limit": limit,
                        "start": start,
                    },
                )
            return data.get("results", [])
        except Exception as e:
            logger.warning(f"列出 Confluence 页面失败: {e}")
            return []

    def get_page_url(self, page_id: str, space_key: str = "") -> str:
        """构建页面 URL。

        注意：Atlassian Cloud 的 URL 格式是 /wiki/spaces/<key>/pages/<id>，
        但由于不同实例 URL 结构可能不同，这里用通用的 viewpage 格式。
        """
        return f"{self._base_url}/pages/viewpage.action?pageId={page_id}"

    # ---- CQL 搜索 ----

    def cql_search(
        self,
        cql: str,
        limit: int = 25,
        start: int = 0,
    ) -> list[dict[str, Any]]:
        """使用 CQL (Confluence Query Language) 搜索。"""
        try:
            data = self._request(
                "GET",
                "/rest/api/content/search",
                params={"cql": cql, "limit": limit, "start": start},
            )
            return data.get("results", [])
        except Exception as e:
            logger.warning(f"CQL 搜索失败: {e}")
            return []

    # ---- 附件 ----

    def list_attachments(self, page_id: str, limit: int = 25) -> list[dict[str, Any]]:
        """列出页面的附件。"""
        try:
            data = self._request(
                "GET",
                f"/rest/api/content/{page_id}/child/attachment",
                params={"limit": limit},
            )
            return data.get("results", [])
        except Exception as e:
            logger.warning(f"列出附件失败: {e}")
            return []


# ============================================================
#  工具函数
# ============================================================

def html_to_storage_format(html: str) -> str:
    """简单的 HTML → Confluence Storage Format 转换。

    Confluence Storage Format 是一种 XHTML 方言。
    这里做基本的转换：提取 body 内容，保留标签结构。
    对于复杂的 HTML，建议使用 Confluence 的 view → storage 转换 API。
    """
    # 提取 body 内容
    body_match = re.search(r"<body[^>]*>(.*?)</body>", html, re.DOTALL | re.IGNORECASE)
    if body_match:
        content = body_match.group(1)
    else:
        content = html

    # 一些基本的清理
    content = content.strip()
    if not content:
        content = "<p></p>"

    return content


def storage_format_to_text(storage_html: str) -> str:
    """将 Confluence Storage Format 转为纯文本（用于 RAG 向量化）。

    去除 XHTML 标签，保留文本内容和基本结构。
    """
    # 移除 XML 声明和 CDATA
    text = re.sub(r"<\?xml[^>]*\?>", "", storage_html)
    text = re.sub(r"<!\[CDATA\[.*?\]\]>", "", text, flags=re.DOTALL)

    # 处理段落和换行：<p>, <br/>, <div>, <h1-6>, <li>, <tr>
    text = re.sub(r"</(p|div|li|tr|h[1-6])>\s*", r"\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(p|div|li|tr|h[1-6])[^>]*>", "", text, flags=re.IGNORECASE)

    # 移除其他所有标签
    text = re.sub(r"<[^>]+>", "", text)

    # 处理 HTML 实体
    import html as _html
    text = _html.unescape(text)

    # 清理多余空行
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()

    return text
