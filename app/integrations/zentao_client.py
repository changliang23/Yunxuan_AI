"""禅道 (ZenTao) API 客户端。

混合架构：
- 查询类操作：优先使用 REST API v1（/api.php/v1/），返回结构化 JSON
- 写入类操作：使用 Session + AJAX 表单提交（已验证稳定可用）
- 认证：REST API v1 使用 Token 认证；AJAX 方式使用 Session + 密码加密

适用于禅道开源版 18.x ~ 22.x。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx

from app.exceptions import PlatformBaseError, ErrorCode
from app.logging_config import get_logger

logger = get_logger(__name__)


class ZentaoError(PlatformBaseError):
    """禅道集成错误。"""

    code = ErrorCode.TOOL_EXECUTION_ERROR
    message = "禅道集成错误"


# ============================================================
#  禅道客户端
# ============================================================


class ZentaoClient:
    """禅道 API 客户端（REST API v1 + Session AJAX 混合架构）。"""

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        timeout: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._username = username
        self._password = password
        self._timeout = timeout
        self._rest_client: httpx.Client | None = None
        self._ajax_client: httpx.Client | None = None
        self._rest_token: str = ""
        self._ajax_logged_in = False

    # ---- 基础属性 ----

    @property
    def rest_client(self) -> httpx.Client:
        """REST API v1 客户端（Token 认证）。"""
        if self._rest_client is None:
            self._rest_client = httpx.Client(
                base_url=self._base_url,
                timeout=self._timeout,
                headers={
                    "User-Agent": "YunxuanAI/1.0 (ZentaoClient)",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            )
        return self._rest_client

    @property
    def ajax_client(self) -> httpx.Client:
        """Session AJAX 客户端（用于创建/更新操作）。"""
        if self._ajax_client is None:
            self._ajax_client = httpx.Client(
                base_url=self._base_url,
                timeout=self._timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": "YunxuanAI/1.0 (ZentaoClient)",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                },
            )
        return self._ajax_client

    @property
    def base_url(self) -> str:
        """禅道实例 base URL。"""
        return self._base_url

    def close(self) -> None:
        if self._rest_client:
            self._rest_client.close()
            self._rest_client = None
        if self._ajax_client:
            self._ajax_client.close()
            self._ajax_client = None
        self._rest_token = ""
        self._ajax_logged_in = False

    # ---- REST API v1 认证 ----

    def _ensure_rest_token(self) -> None:
        """确保 REST API token 有效。"""
        if self._rest_token:
            return
        try:
            resp = self.rest_client.post(
                "/api.php/v1/tokens",
                json={"account": self._username, "password": self._password},
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("token", "")
            if not token:
                raise ZentaoError(
                    f"禅道 REST API 登录失败: {data.get('error', '未知错误')}",
                    details={"username": self._username},
                )
            self._rest_token = token
            # 给客户端加上 Token header
            self.rest_client.headers["Token"] = token
            logger.info("禅道 REST API 登录成功: user=%s", self._username)
        except ZentaoError:
            raise
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST API 登录失败: {e}",
                details={"username": self._username},
            ) from e

    # ---- Session AJAX 认证 ----

    def _ensure_ajax_session(self) -> None:
        """确保 AJAX Session 已登录。"""
        if self._ajax_logged_in:
            return
        self._ajax_login()

    def _ajax_login(self) -> None:
        """使用 Session + 密码加密方式登录（AJAX）。"""
        # 1. 访问登录页，获取 Session Cookie
        try:
            resp = self.ajax_client.get("/index.php", params={"m": "user", "f": "login"})
            resp.raise_for_status()
        except Exception as e:
            raise ZentaoError(
                f"禅道连接失败: {e}",
                details={"base_url": self._base_url},
            ) from e

        # 2. 获取随机码 rand
        try:
            resp = self.ajax_client.get(
                "/index.php",
                params={"m": "user", "f": "refreshRandom"},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            resp.raise_for_status()
            rand = resp.text.strip()
        except Exception as e:
            raise ZentaoError(
                f"获取禅道随机码失败: {e}",
                details={"username": self._username},
            ) from e

        # 3. 加密密码: md5(md5(password) + rand)
        pwd_md5 = hashlib.md5(self._password.encode()).hexdigest()
        encrypted_pwd = hashlib.md5((pwd_md5 + rand).encode()).hexdigest()

        # 4. AJAX 提交登录
        try:
            resp = self.ajax_client.post(
                "/index.php",
                params={"m": "user", "f": "login"},
                data={
                    "account": self._username,
                    "password": encrypted_pwd,
                    "passwordStrength": "2",
                    "referer": "/",
                    "verifyRand": rand,
                    "keepLogin": "0",
                },
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Referer": f"{self._base_url}/index.php?m=user&f=login",
                    "Origin": self._base_url,
                },
            )
            resp.raise_for_status()
            result = resp.json()
        except json.JSONDecodeError:
            # 可能登录成功后被重定向了，检查登录状态
            try:
                self._check_ajax_login_status()
                self._ajax_logged_in = True
                logger.info("禅道 AJAX 登录成功: user=%s", self._username)
                return
            except Exception as e:
                raise ZentaoError(
                    f"禅道 AJAX 登录响应解析失败: {e}",
                    details={"username": self._username},
                ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 AJAX 登录请求失败: {e}",
                details={"username": self._username},
            ) from e

        if result.get("result") != "success":
            message = result.get("message", result.get("reason", "未知错误"))
            raise ZentaoError(
                f"禅道 AJAX 登录失败: {message}",
                details={"username": self._username, "result": result},
            )

        self._ajax_logged_in = True
        logger.info("禅道 AJAX 登录成功: user=%s", self._username)

    def _check_ajax_login_status(self) -> bool:
        """检查 AJAX Session 是否登录。"""
        resp = self.ajax_client.get(
            "/index.php",
            params={"m": "my", "f": "index", "t": "json"},
        )
        resp.raise_for_status()
        result = resp.json()
        data = json.loads(result.get("data", "{}"))
        title = data.get("title", "")
        return "登录" not in title and not data.get("loginExpired", False)

    # ---- REST API v1 通用请求 ----

    def _rest_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """REST API v1 GET 请求。"""
        self._ensure_rest_token()
        url = f"/api.php/v1/{path.lstrip('/')}"
        try:
            resp = self.rest_client.get(url, params=params or {})
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500] if e.response.text else ""
            raise ZentaoError(
                f"禅道 REST API GET {path} 失败: {e.response.status_code} - {detail}",
                details={"path": path, "status": e.response.status_code},
            ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST API 请求失败 GET {path}: {e}",
                details={"path": path},
            ) from e

        if isinstance(data, dict) and data.get("error"):
            raise ZentaoError(
                f"禅道 REST API {path} 业务失败: {data['error']}",
                details={"path": path, "error": data["error"]},
            )

        return data if isinstance(data, dict) else {"_raw": data}

    def _rest_post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """REST API v1 POST 请求。"""
        self._ensure_rest_token()
        url = f"/api.php/v1/{path.lstrip('/')}"
        try:
            resp = self.rest_client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500] if e.response.text else ""
            raise ZentaoError(
                f"禅道 REST API POST {path} 失败: {e.response.status_code} - {detail}",
                details={"path": path, "status": e.response.status_code},
            ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST API 请求失败 POST {path}: {e}",
                details={"path": path},
            ) from e

        if isinstance(data, dict) and data.get("error"):
            raise ZentaoError(
                f"禅道 REST API {path} 业务失败: {data['error']}",
                details={"path": path, "error": data["error"]},
            )

        return data if isinstance(data, dict) else {"_raw": data}

    # ---- REST API v2 通用请求 ----

    def _rest_v2_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """REST API v2 GET 请求。"""
        self._ensure_rest_token()
        url = f"/api.php/v2/{path.lstrip('/')}"
        try:
            resp = self.rest_client.get(url, params=params or {})
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500] if e.response.text else ""
            raise ZentaoError(
                f"禅道 REST v2 GET {path} 失败: {e.response.status_code} - {detail}",
                details={"path": path, "status": e.response.status_code},
            ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST v2 请求失败 GET {path}: {e}",
                details={"path": path},
            ) from e

        if isinstance(data, dict) and data.get("status") == "fail":
            raise ZentaoError(
                f"禅道 REST v2 {path} 业务失败: {data.get('message', '未知错误')}",
                details={"path": path, "message": data.get("message")},
            )

        return data if isinstance(data, dict) else {"_raw": data}

    def _rest_v2_post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """REST API v2 POST 请求。"""
        self._ensure_rest_token()
        url = f"/api.php/v2/{path.lstrip('/')}"
        try:
            resp = self.rest_client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500] if e.response.text else ""
            raise ZentaoError(
                f"禅道 REST v2 POST {path} 失败: {e.response.status_code} - {detail}",
                details={"path": path, "status": e.response.status_code},
            ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST v2 请求失败 POST {path}: {e}",
                details={"path": path},
            ) from e

        if isinstance(data, dict) and data.get("status") == "fail":
            raise ZentaoError(
                f"禅道 REST v2 {path} 业务失败: {data.get('message', '未知错误')}",
                details={"path": path, "message": data.get("message")},
            )

        return data if isinstance(data, dict) else {"_raw": data}

    def _rest_v2_put(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """REST API v2 PUT 请求。"""
        self._ensure_rest_token()
        url = f"/api.php/v2/{path.lstrip('/')}"
        try:
            resp = self.rest_client.put(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:500] if e.response.text else ""
            raise ZentaoError(
                f"禅道 REST v2 PUT {path} 失败: {e.response.status_code} - {detail}",
                details={"path": path, "status": e.response.status_code},
            ) from e
        except Exception as e:
            raise ZentaoError(
                f"禅道 REST v2 请求失败 PUT {path}: {e}",
                details={"path": path},
            ) from e

        if isinstance(data, dict) and data.get("status") == "fail":
            raise ZentaoError(
                f"禅道 REST v2 {path} 业务失败: {data.get('message', '未知错误')}",
                details={"path": path, "message": data.get("message")},
            )

        return data if isinstance(data, dict) else {"_raw": data}

    # ---- AJAX 通用请求（用于创建/更新/状态变更）----

    def _ajax_post(
        self,
        module: str,
        func: str,
        data: dict[str, Any],
        *,
        params: dict[str, Any] | None = None,
        auto_retry: bool = True,
    ) -> dict[str, Any]:
        """AJAX POST 请求（X-Requested-With header）。

        用于操作类请求：创建、修改、删除、状态变更等。
        """
        self._ensure_ajax_session()

        query_params: dict[str, Any] = {"m": module, "f": func}
        if params:
            query_params.update(params)

        try:
            resp = self.ajax_client.post(
                "/index.php",
                params=query_params,
                data=data,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Referer": f"{self._base_url}/index.php?m={module}&f={func}",
                    "Origin": self._base_url,
                },
                follow_redirects=False,
            )
        except Exception as e:
            raise ZentaoError(
                f"禅道 AJAX 请求失败 {module}-{func}: {e}",
                details={"module": module, "func": func},
            ) from e

        # 302 重定向通常表示成功
        if resp.status_code == 302:
            location = resp.headers.get("Location", "")
            return {"result": "success", "location": location, "status_code": 302}

        # 200 + JSON 响应
        if resp.status_code == 200:
            try:
                result = resp.json()
            except (json.JSONDecodeError, TypeError):
                if auto_retry and "登录" in resp.text and "用户" in resp.text:
                    logger.warning("禅道 AJAX Session 过期，重新登录")
                    self._ajax_logged_in = False
                    return self._ajax_post(module, func, data, params=params, auto_retry=False)
                if resp.text.strip() == "":
                    # 某些接口成功返回空 body
                    return {"result": "success", "status_code": 200, "empty_body": True}
                raise ZentaoError(
                    f"禅道 AJAX API {module}-{func} 返回非 JSON 响应",
                    details={"module": module, "func": func, "body": resp.text[:500]},
                )

            result_val = result.get("result", result.get("status", ""))
            if result_val not in ("success", "saved"):
                message = result.get("message", result.get("reason", "未知错误"))
                raise ZentaoError(
                    f"禅道 AJAX API {module}-{func} 业务失败: {message}",
                    details={"module": module, "func": func, "result": result},
                )

            return result

        detail = resp.text[:500] if resp.text else ""
        raise ZentaoError(
            f"禅道 AJAX API {module}-{func} 失败: {resp.status_code} - {detail}",
            details={"module": module, "func": func, "status": resp.status_code},
        )

    # ============================================================
    #  产品 (Product)
    # ============================================================

    def list_products(self) -> list[dict[str, Any]]:
        """列出所有产品。"""
        data = self._rest_get("products")
        products = data.get("products", [])
        return products if isinstance(products, list) else []

    def get_product(self, product_id: int | str) -> dict[str, Any]:
        """获取产品详情。"""
        return self._rest_get(f"products/{product_id}")

    def create_product(
        self,
        name: str,
        code: str,
        *,
        desc: str = "",
        po: str = "",
        qd: str = "",
        rd: str = "",
        acl: str = "open",
        product_type: str = "normal",
    ) -> dict[str, Any]:
        """创建产品。"""
        form_data = {
            "name": name,
            "code": code,
            "line": "",
            "type": product_type,
            "desc": desc,
            "PO": po or self._username,
            "QD": qd or self._username,
            "RD": rd or self._username,
            "acl": acl,
        }
        before = {p["name"]: p["id"] for p in self.list_products()}
        self._ajax_post("product", "create", form_data)
        after = {p["name"]: p["id"] for p in self.list_products()}
        new_id = after.get(name)
        if new_id is None:
            raise ZentaoError(f"产品创建后未找到: {name}")
        return {"id": new_id, "name": name, "code": code}

    # ============================================================
    #  项目 (Project)
    # ============================================================

    def list_projects(self) -> list[dict[str, Any]]:
        """列出所有项目。"""
        data = self._rest_get("projects")
        projects = data.get("projects", [])
        return projects if isinstance(projects, list) else []

    def get_project(self, project_id: int | str) -> dict[str, Any]:
        """获取项目详情。"""
        return self._rest_get(f"projects/{project_id}")

    def create_project(
        self,
        name: str,
        code: str,
        *,
        begin: str = "",
        end: str = "",
        desc: str = "",
        pm: str = "",
        acl: str = "open",
        model: str = "scrum",
        project_type: str = "project",
        product_id: int | str | None = None,
    ) -> dict[str, Any]:
        """创建项目。"""
        form_data: dict[str, Any] = {
            "name": name,
            "code": code,
            "begin": begin,
            "end": end,
            "desc": desc,
            "PM": pm or self._username,
            "PO": self._username,
            "QD": self._username,
            "RD": self._username,
            "acl": acl,
            "model": model,
            "type": project_type,
            "budget": "0",
            "hasProduct": "1" if product_id else "0",
            "visions": "rnd",
            "displayCards": "0",
            "fluidBoard": "0",
            "multiple": "0",
            "parallel": "0",
            "storyType": "story",
            "workflowGroup": "0",
            "team": name[:30],
            "whitelist[]": "",
            "auth": "",
            "output": "",
            "milestone": "0",
            "pri": "1",
            "percent": "0.00",
            "days": "0",
            "attribute": "",
            "category": "",
            "lifetime": "",
        }
        if product_id:
            form_data["products[]"] = str(product_id)
            form_data["plans[]"] = ""

        before = {p["name"]: p["id"] for p in self.list_projects() if isinstance(p, dict)}
        self._ajax_post("project", "create", form_data)
        after = {p["name"]: p["id"] for p in self.list_projects() if isinstance(p, dict)}
        new_id = after.get(name)
        if new_id is None:
            raise ZentaoError(f"项目创建后未找到: {name}")
        return {"id": new_id, "name": name, "code": code}

    # ============================================================
    #  执行 (Execution / Sprint)
    # ============================================================

    def list_executions(self, project_id: int | str) -> list[dict[str, Any]]:
        """列出项目下的执行（迭代）。"""
        data = self._rest_get("executions", params={"project": project_id})
        executions = data.get("executions", [])
        return executions if isinstance(executions, list) else []

    def get_execution(self, execution_id: int | str) -> dict[str, Any]:
        """获取执行详情。"""
        return self._rest_get(f"executions/{execution_id}")

    def create_execution(
        self,
        project_id: int | str,
        name: str,
        *,
        code: str = "",
        begin: str = "",
        end: str = "",
        desc: str = "",
        execution_type: str = "sprint",
    ) -> dict[str, Any]:
        """创建执行（迭代）。

        使用 REST API v1，project 作为 URL 查询参数传递。
        """
        body = {
            "name": name,
            "code": code or name.lower().replace(" ", "-"),
            "begin": begin,
            "end": end,
            "desc": desc,
            "type": execution_type,
        }
        # 禅道 REST API v1 需要 project 作为查询参数
        return self._rest_post(f"executions?project={project_id}", body)

    # ============================================================
    #  需求 (Story)
    # ============================================================

    def create_story(
        self,
        product_id: int | str,
        title: str,
        spec: str,
        *,
        verify: str = "",
        pri: int = 3,
        category: str = "feature",
        estimate: float = 0.0,
        source: str = "",
        assigned_to: str = "",
        keywords: str = "",
    ) -> dict[str, Any]:
        """创建需求（研发需求）。"""
        form_data: dict[str, Any] = {
            "title": title,
            "spec": spec,
            "verify": verify,
            "pri": str(pri),
            "category": category,
            "estimate": str(estimate),
            "source": source or "customer",
            "sourceNote": "",
            "keywords": keywords,
            "uid": "",
            "module": "0",
            "plan": "0",
            "bug": "0",
            "task": "0",
            "story": "0",
            "type": "story",
            "status": "active",
            "needNotReview": "0",
            "reviewer[]": assigned_to or self._username,
            "mailto[]": "",
            "files[]": "",
            "fileList": "[]",
            "children": "",
        }
        if assigned_to:
            form_data["assignedTo"] = assigned_to

        before_ids = {s["id"] for s in self.list_stories(product_id) if isinstance(s, dict) and "id" in s}
        self._ajax_post(
            "story", "create",
            form_data,
            params={"productID": product_id},
        )
        stories = self.list_stories(product_id)
        new_stories = [s for s in stories if isinstance(s, dict) and s.get("id") not in before_ids]
        if not new_stories:
            for s in stories:
                if isinstance(s, dict) and s.get("title") == title:
                    return s
            raise ZentaoError(f"需求创建后未找到: {title}")
        return new_stories[-1]

    def get_story(self, story_id: int | str) -> dict[str, Any]:
        """获取需求详情。"""
        return self._rest_get(f"stories/{story_id}")

    def list_stories(self, product_id: int | str) -> list[dict[str, Any]]:
        """列出产品下的需求列表。"""
        data = self._rest_get("stories", params={"product": product_id})
        # REST API 返回 stories 和 requirements 两个列表
        stories = data.get("stories", [])
        return stories if isinstance(stories, list) else []

    def change_story_status(
        self,
        story_id: int | str,
        action: str,
        **kwargs,
    ) -> dict[str, Any]:
        """变更需求状态。"""
        valid_actions = {"review", "change", "close", "activate", "assign", "estimateneed", "needconfirm"}
        if action not in valid_actions:
            logger.warning("未知的需求动作: %s，尝试直接调用", action)

        self._ajax_post(
            "story", action,
            kwargs or {"comment": ""},
            params={"storyID": story_id},
        )
        return self.get_story(story_id)

    # ============================================================
    #  任务 (Task)
    # ============================================================

    def create_task(
        self,
        execution_id: int | str,
        name: str,
        *,
        task_type: str = "devel",
        pri: int = 3,
        estimate: float = 0.0,
        desc: str = "",
        assigned_to: str = "",
        story_id: int | str | None = None,
        est_started: str = "",
        deadline: str = "",
    ) -> dict[str, Any]:
        """创建任务。

        使用 REST API v1: POST executions/{id}/tasks
        注意：estStarted 和 deadline 是必填字段，有默认值。
        """
        import datetime

        # 预计开始和截止日期是必填项，给默认值
        today = datetime.date.today()
        if not est_started:
            est_started = today.strftime("%Y-%m-%d")
        if not deadline:
            # 默认 7 天后截止
            deadline = (today + datetime.timedelta(days=7)).strftime("%Y-%m-%d")

        body: dict[str, Any] = {
            "name": name,
            "type": task_type,
            "pri": pri,
            "estimate": estimate if estimate > 0 else 1,  # 预计工时至少 1 小时
            "desc": desc,
            "estStarted": est_started,
            "deadline": deadline,
            "assignedTo": assigned_to or self._username,
            "module": 0,
            "story": int(story_id) if story_id else 0,
        }

        result = self._rest_post(f"executions/{execution_id}/tasks", body)
        if not result or not result.get("id"):
            raise ZentaoError(f"任务创建失败: {name}")
        return result

    def get_task(self, task_id: int | str) -> dict[str, Any]:
        """获取任务详情。"""
        return self._rest_get(f"tasks/{task_id}")

    def list_tasks(self, execution_id: int | str) -> list[dict[str, Any]]:
        """列出执行下的任务。"""
        data = self._rest_get("tasks", params={"execution": execution_id})
        tasks = data.get("tasks", [])
        return tasks if isinstance(tasks, list) else []

    def update_task_status(
        self,
        task_id: int | str,
        action: str,
        **kwargs,
    ) -> dict[str, Any]:
        """更新任务状态。"""
        valid_actions = {"start", "finish", "close", "pause", "continue", "cancel", "restart", "assign"}
        if action not in valid_actions:
            logger.warning("未知的任务动作: %s，尝试直接调用", action)

        form_data = dict(kwargs) if kwargs else {"comment": ""}

        # start 动作需要消耗和剩余工时，避免校验失败
        if action == "start":
            form_data.setdefault("consumed", 0)
            form_data.setdefault("left", 1)
            if form_data["consumed"] == 0 and form_data["left"] == 0:
                form_data["left"] = 1

        self._ajax_post(
            "task", action,
            form_data,
            params={"taskID": task_id},
        )
        return self.get_task(task_id)

    # ============================================================
    #  Bug
    # ============================================================

    def create_bug(
        self,
        product_id: int | str,
        title: str,
        steps: str,
        *,
        severity: int = 3,
        pri: int = 2,
        bug_type: str = "codeerror",
        opened_build: str = "trunk",
        assigned_to: str = "",
        story_id: int | str | None = None,
        task_id: int | str | None = None,
        keywords: str = "",
        os: str = "",
        browser: str = "",
    ) -> dict[str, Any]:
        """创建 Bug。

        使用 REST API v1: POST bugs?product={product_id}
        """
        body: dict[str, Any] = {
            "title": title,
            "steps": steps,
            "severity": severity,
            "pri": pri,
            "type": bug_type,
            "keywords": keywords,
            "os": os,
            "browser": browser,
            "openedBuild": opened_build,
            "module": 0,
            "assignedTo": assigned_to or self._username,
        }
        if story_id:
            body["story"] = int(story_id)
        if task_id:
            body["task"] = int(task_id)

        result = self._rest_post(f"bugs?product={product_id}", body)
        if not result or not result.get("id"):
            raise ZentaoError(f"Bug 创建失败: {title}")
        return result

    def get_bug(self, bug_id: int | str) -> dict[str, Any]:
        """获取 Bug 详情。"""
        return self._rest_get(f"bugs/{bug_id}")

    def list_bugs(self, product_id: int | str) -> list[dict[str, Any]]:
        """列出产品下的 Bug 列表。"""
        data = self._rest_get("bugs", params={"product": product_id})
        bugs = data.get("bugs", [])
        return bugs if isinstance(bugs, list) else []

    def resolve_bug(
        self,
        bug_id: int | str,
        resolution: str = "fixed",
        *,
        resolved_build: str = "trunk",
        assigned_to: str = "",
        comment: str = "",
    ) -> dict[str, Any]:
        """解决 Bug。"""
        form_data = {
            "resolution": resolution,
            "resolvedBuild": resolved_build,
            "comment": comment,
        }
        if assigned_to:
            form_data["assignedTo"] = assigned_to

        self._ajax_post(
            "bug", "resolve",
            form_data,
            params={"bugID": bug_id},
        )
        return self.get_bug(bug_id)

    def close_bug(self, bug_id: int | str, *, comment: str = "") -> dict[str, Any]:
        """关闭 Bug。"""
        self._ajax_post(
            "bug", "close",
            {"comment": comment},
            params={"bugID": bug_id},
        )
        return self.get_bug(bug_id)

    def activate_bug(self, bug_id: int | str, *, comment: str = "") -> dict[str, Any]:
        """激活 Bug（重新打开）。"""
        self._ajax_post(
            "bug", "activate",
            {"comment": comment},
            params={"bugID": bug_id},
        )
        return self.get_bug(bug_id)

    def confirm_bug(self, bug_id: int | str, *, comment: str = "") -> dict[str, Any]:
        """确认 Bug。"""
        self._ajax_post(
            "bug", "confirmBug",
            {"comment": comment},
            params={"bugID": bug_id},
        )
        return self.get_bug(bug_id)

    # ============================================================
    #  文档 (Doc)
    # ============================================================

    def list_doc_libs(
        self,
        *,
        product_id: int | str | None = None,
        project_id: int | str | None = None,
    ) -> list[dict[str, Any]]:
        """列出文档库。

        Args:
            product_id: 产品 ID（产品文档库）
            project_id: 项目 ID（项目文档库）

        Returns:
            文档库列表，每项含 id, name
        """
        # 文档库使用 REST API v1（已验证可用）
        params: dict[str, Any] = {}
        if product_id:
            params["type"] = "product"
            params["objectID"] = product_id
        elif project_id:
            params["type"] = "project"
            params["objectID"] = project_id

        data = self._rest_get("doclibs", params=params)
        libs = data.get("libs", [])
        if isinstance(libs, list):
            return libs
        if isinstance(libs, dict):
            return [{"id": k, "name": v} for k, v in libs.items()]
        return []

    def create_doc(
        self,
        lib_id: int | str,
        title: str,
        content: str,
        *,
        doc_type: str = "html",
        module_id: int | str = "",
        keywords: str = "",
        summary: str = "",
        product_id: int | str | None = None,
        project_id: int | str | None = None,
    ) -> dict[str, Any]:
        """创建文档。

        使用 REST API v2，需要 objectType 和 objectID。
        如果没有传 product_id 或 project_id，会尝试从文档库推断。

        Args:
            lib_id: 文档库 ID
            title: 文档标题
            content: 文档内容（HTML）
            doc_type: 内容类型 (html/markdown/url/text)
            module_id: 模块 ID
            keywords: 关键词
            summary: 摘要
            product_id: 所属产品 ID（v2 API 需要）
            project_id: 所属项目 ID（v2 API 需要）

        Returns:
            新文档信息
        """
        # 构造 v2 API 参数
        body: dict[str, Any] = {
            "libID": str(lib_id),
            "title": title,
            "content": content,
            "type": doc_type,
            "keywords": keywords,
            "digest": summary,
            "module": str(module_id) if module_id else "0",
        }

        # 确定 objectType 和 objectID
        if product_id:
            body["objectType"] = "product"
            body["objectID"] = str(product_id)
        elif project_id:
            body["objectType"] = "project"
            body["objectID"] = str(project_id)
        else:
            # 默认假设是产品文档库，用 lib_id 对应的产品
            # 从文档库列表推断
            libs = self.list_doc_libs()
            # 先试所有类型
            for obj_type in ["product", "project", "execution"]:
                body["objectType"] = obj_type
                body["objectID"] = str(lib_id)
                try:
                    data = self._rest_v2_post("docs", body)
                    if data.get("status") == "success":
                        return data.get("doc", {"id": data.get("id"), "title": title})
                except ZentaoError:
                    continue
            raise ZentaoError(f"无法创建文档，请指定 product_id 或 project_id")

        data = self._rest_v2_post("docs", body)
        if data.get("status") == "success":
            return data.get("doc", {"id": data.get("id"), "title": title})
        return data

    def get_doc(self, doc_id: int | str) -> dict[str, Any]:
        """获取文档详情（使用 v1 API）。"""
        return self._rest_get(f"docs/{doc_id}")

    def list_docs(self, lib_id: int | str) -> list[dict[str, Any]]:
        """列出文档库下的文档。

        使用 REST API v1 的 doclibs/{id} 端点。
        """
        data = self._rest_get(f"doclibs/{lib_id}")
        docs = data.get("docs", [])
        return docs if isinstance(docs, list) else []

    def update_doc(
        self,
        doc_id: int | str,
        *,
        title: str | None = None,
        content: str | None = None,
        doc_type: str | None = None,
        keywords: str | None = None,
        summary: str | None = None,
    ) -> dict[str, Any]:
        """更新文档（使用 REST API v2）。"""
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if content is not None:
            body["content"] = content
        if doc_type is not None:
            body["type"] = doc_type
        if keywords is not None:
            body["keywords"] = keywords
        if summary is not None:
            body["digest"] = summary

        data = self._rest_v2_put(f"docs/{doc_id}", body)
        if data.get("status") == "success":
            return data.get("doc", {"id": doc_id, "title": title or ""})
        return data

    def get_doc_url(self, doc_id: int | str) -> str:
        """构建文档的 Web URL。"""
        return f"{self._base_url}/index.php?m=doc&f=view&docID={doc_id}"
