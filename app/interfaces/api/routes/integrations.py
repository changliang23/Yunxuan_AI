"""外部集成路由。

提供 Jira、Confluence、禅道 (ZenTao)、Git、CI/CD 等外部系统的集成管理 API。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.logging_config import get_logger
from ..schemas import (
    ConfluencePageRequest,
    ConfluencePageResponse,
    IntegrationStatus,
    JiraIssueCreateRequest,
    JiraIssueResponse,
)

logger = get_logger(__name__)
router = APIRouter()


@router.get("", summary="集成状态总览")
async def list_integrations():
    """获取所有外部系统集成的连接状态。"""
    settings = get_settings()

    integrations = [
        IntegrationStatus(
            name="jira",
            enabled=bool(settings.integrations.jira.base_url),
            connected=_test_jira_connection(),
            config={
                "base_url": settings.integrations.jira.base_url,
                "default_project": settings.integrations.jira.default_project,
                "provider": settings.integrations.jira.provider,
            },
        ),
        IntegrationStatus(
            name="confluence",
            enabled=settings.integrations.confluence.enabled,
            connected=_test_confluence_connection(),
            config={
                "base_url": settings.integrations.confluence.base_url,
                "default_space": settings.integrations.confluence.default_space,
            },
        ),
        IntegrationStatus(
            name="zentao",
            enabled=settings.integrations.zentao.enabled,
            connected=_test_zentao_connection(),
            config={
                "base_url": settings.integrations.zentao.base_url,
                "default_product": settings.integrations.zentao.default_product,
            },
        ),
        IntegrationStatus(
            name="git",
            enabled=bool(settings.git.remote_url),
            connected=bool(settings.git.remote_url),
            config={
                "remote_url": settings.git.remote_url,
                "branch_prefix": settings.git.branch_prefix,
            },
        ),
        IntegrationStatus(
            name="ci_cd",
            enabled=bool(settings.ci.trigger_token),
            connected=bool(settings.ci.trigger_token),
            config={
                "platform": settings.ci.platform,
                "workflow_name": settings.ci.workflow_name,
            },
        ),
    ]

    return {"integrations": integrations, "total": len(integrations)}


@router.get("/jira/projects", summary="Jira 项目列表")
async def jira_projects():
    """获取 Jira 中的项目列表。"""
    settings = get_settings()
    if not settings.integrations.jira.base_url:
        raise HTTPException(status_code=400, detail="Jira 未配置")

    # TODO: 调用真实 Jira API
    return {
        "projects": [
            {"key": "AIENG", "name": "AI Engineering Platform"},
            {"key": "TEST", "name": "测试项目"},
        ],
        "total": 2,
    }


@router.post("/jira/issues", response_model=JiraIssueResponse, summary="创建 Jira Issue")
async def jira_create_issue(req: JiraIssueCreateRequest):
    """在 Jira 中创建新的 Issue (Story/Bug/Task 等)。"""
    settings = get_settings()
    if not settings.integrations.jira.base_url:
        raise HTTPException(status_code=400, detail="Jira 未配置")

    # TODO: 调用真实 Jira API
    issue_key = f"{req.project}-{1000 + hash(req.summary) % 9000}"

    return JiraIssueResponse(
        key=issue_key,
        url=f"{settings.integrations.jira.base_url}/browse/{issue_key}",
        summary=req.summary,
        status=settings.integrations.jira.todo_status,
    )


@router.get("/jira/issues/{issue_key}", summary="获取 Jira Issue")
async def jira_get_issue(issue_key: str):
    """获取指定 Jira Issue 的详情。"""
    # TODO: 调用真实 Jira API
    return {
        "key": issue_key,
        "summary": f"Issue {issue_key}",
        "status": "进行中",
        "assignee": "unassigned",
        "created": "2024-01-01T00:00:00Z",
    }


@router.get("/confluence/spaces", summary="Confluence 空间列表")
async def confluence_spaces():
    """获取 Confluence 中的空间列表。"""
    settings = get_settings()
    if not settings.integrations.confluence.enabled:
        raise HTTPException(status_code=400, detail="Confluence 未启用")

    return {
        "spaces": [
            {"key": "AIENG", "name": "AI Engineering", "type": "global"},
            {"key": "DOCS", "name": "文档中心", "type": "global"},
        ],
        "total": 2,
    }


@router.post("/confluence/pages", response_model=ConfluencePageResponse, summary="创建 Confluence 页面")
async def confluence_create_page(req: ConfluencePageRequest):
    """在 Confluence 中创建新页面。"""
    settings = get_settings()
    if not settings.integrations.confluence.enabled:
        raise HTTPException(status_code=400, detail="Confluence 未启用")

    # TODO: 调用真实 Confluence API
    page_id = str(abs(hash(req.title)) % 1000000)

    return ConfluencePageResponse(
        page_id=page_id,
        title=req.title,
        url=f"{settings.integrations.confluence.base_url}/wiki/pages/viewpage.action?pageId={page_id}",
        space=req.space,
    )


@router.get("/zentao/products", summary="禅道产品列表")
async def zentao_products():
    """获取禅道中的产品列表。"""
    settings = get_settings()
    if not settings.integrations.zentao.enabled:
        raise HTTPException(status_code=400, detail="禅道未启用")

    return {
        "products": [
            {"id": 1, "name": "云萱AI平台"},
            {"id": 2, "name": "测试管理系统"},
        ],
        "total": 2,
    }


@router.post("/test", summary="测试集成连接")
async def test_integration(name: str):
    """测试指定集成的连接状态。"""
    tests = {
        "jira": _test_jira_connection,
        "confluence": _test_confluence_connection,
        "zentao": _test_zentao_connection,
        "git": lambda: True,
        "ci_cd": lambda: True,
    }
    if name not in tests:
        raise HTTPException(status_code=404, detail=f"未知集成: {name}")

    connected = tests[name]()
    return {"name": name, "connected": connected}


# ============================================================
#  各集成配置 CRUD
# ============================================================

@router.get("/jira/config", summary="获取 Jira 配置")
async def get_jira_config():
    """获取 Jira 集成的完整配置。"""
    settings = get_settings()
    jira = settings.integrations.jira
    return {
        "provider": jira.provider,
        "base_url": jira.base_url,
        "username": jira.username,
        "api_token": "***" if jira.api_token else "",
        "timeout": jira.timeout,
        "default_project": jira.default_project,
        "default_issue_type": jira.default_issue_type,
        "default_priority": jira.default_priority,
        "story_issue_type": jira.story_issue_type,
        "bug_issue_type": jira.bug_issue_type,
        "task_issue_type": jira.task_issue_type,
        "subtask_issue_type": jira.subtask_issue_type,
        "epic_issue_type": jira.epic_issue_type,
        "todo_status": jira.todo_status,
        "in_progress_status": jira.in_progress_status,
        "done_status": jira.done_status,
        "blocked_status": jira.blocked_status,
        "bug_default_priority": jira.bug_default_priority,
    }


@router.put("/jira/config", summary="更新 Jira 配置")
async def update_jira_config(req: dict):
    """更新 Jira 集成配置（仅内存生效，生产环境建议写入配置文件）。"""
    settings = get_settings()
    jira = settings.integrations.jira
    for key, value in req.items():
        if hasattr(jira, key) and value is not None:
            if key == "api_token" and value == "***":
                continue  # 掩码值不更新
            setattr(jira, key, value)
    return {"message": "Jira 配置已更新", "success": True}


@router.get("/confluence/config", summary="获取 Confluence 配置")
async def get_confluence_config():
    """获取 Confluence 集成的完整配置。"""
    settings = get_settings()
    conf = settings.integrations.confluence
    return {
        "provider": conf.provider,
        "base_url": conf.base_url,
        "username": conf.username,
        "api_token": "***" if conf.api_token else "",
        "timeout": conf.timeout,
        "context_path": conf.context_path,
        "default_space": conf.default_space,
        "default_parent_page_id": conf.default_parent_page_id,
        "enabled": conf.enabled,
        "report_title_prefix": conf.report_title_prefix,
    }


@router.put("/confluence/config", summary="更新 Confluence 配置")
async def update_confluence_config(req: dict):
    """更新 Confluence 集成配置。"""
    settings = get_settings()
    conf = settings.integrations.confluence
    for key, value in req.items():
        if hasattr(conf, key) and value is not None:
            if key == "api_token" and value == "***":
                continue
            setattr(conf, key, value)
    return {"message": "Confluence 配置已更新", "success": True}


@router.get("/zentao/config", summary="获取禅道配置")
async def get_zentao_config():
    """获取禅道 (ZenTao) 集成配置。"""
    settings = get_settings()
    zt = settings.integrations.zentao
    return {
        "base_url": zt.base_url,
        "username": zt.username,
        "password": "***" if zt.password else "",
        "timeout": zt.timeout,
        "default_product": zt.default_product,
        "default_project": zt.default_project,
        "default_execution": zt.default_execution,
        "default_story_pri": zt.default_story_pri,
        "default_task_pri": zt.default_task_pri,
        "bug_default_severity": zt.bug_default_severity,
        "bug_default_pri": zt.bug_default_pri,
        "doc_default_type": zt.doc_default_type,
        "enabled": zt.enabled,
    }


@router.put("/zentao/config", summary="更新禅道配置")
async def update_zentao_config(req: dict):
    """更新禅道集成配置。"""
    settings = get_settings()
    zt = settings.integrations.zentao
    for key, value in req.items():
        if hasattr(zt, key) and value is not None:
            if key == "password" and value == "***":
                continue
            setattr(zt, key, value)
    return {"message": "禅道配置已更新", "success": True}


@router.get("/git/config", summary="获取 Git 配置")
async def get_git_config():
    """获取 Git 集成配置。"""
    settings = get_settings()
    git = settings.git
    return {
        "remote_url": git.remote_url,
        "token": "***" if git.token else "",
        "branch_prefix": git.branch_prefix,
    }


@router.put("/git/config", summary="更新 Git 配置")
async def update_git_config(req: dict):
    """更新 Git 集成配置。"""
    settings = get_settings()
    git = settings.git
    for key, value in req.items():
        if hasattr(git, key) and value is not None:
            if key == "token" and value == "***":
                continue
            setattr(git, key, value)
    return {"message": "Git 配置已更新", "success": True}


@router.get("/ci-cd/config", summary="获取 CI/CD 配置")
async def get_ci_cd_config():
    """获取 CI/CD 集成配置。"""
    settings = get_settings()
    ci = settings.ci
    return {
        "platform": ci.platform,
        "workflow_name": ci.workflow_name,
        "trigger_token": "***" if ci.trigger_token else "",
    }


@router.put("/ci-cd/config", summary="更新 CI/CD 配置")
async def update_ci_cd_config(req: dict):
    """更新 CI/CD 集成配置。"""
    settings = get_settings()
    ci = settings.ci
    for key, value in req.items():
        if hasattr(ci, key) and value is not None:
            if key == "trigger_token" and value == "***":
                continue
            setattr(ci, key, value)
    return {"message": "CI/CD 配置已更新", "success": True}


@router.get("/test-management/config", summary="获取测试管理配置")
async def get_test_management_config():
    """获取测试管理工具配置。"""
    settings = get_settings()
    tm = settings.test_management
    return {
        "enabled": tm.enabled,
        "provider": tm.provider,
        "default_product": tm.default_product,
        "default_version": tm.default_version,
        "default_build": tm.default_build,
        "default_category": tm.default_category,
    }


@router.put("/test-management/config", summary="更新测试管理配置")
async def update_test_management_config(req: dict):
    """更新测试管理配置。"""
    settings = get_settings()
    tm = settings.test_management
    for key, value in req.items():
        if hasattr(tm, key) and value is not None:
            setattr(tm, key, value)
    return {"message": "测试管理配置已更新", "success": True}


# ---- 辅助函数 ----

def _http_get(url: str, username: str = "", token: str = "", timeout: float = 5.0) -> int:
    """轻量 GET 请求，返回 HTTP 状态码；网络异常返回 0。"""
    import base64
    try:
        import httpx
        headers = {}
        if username and token:
            raw = f"{username}:{token}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
        resp = httpx.get(url, headers=headers, timeout=timeout, verify=False)
        return resp.status_code
    except Exception:
        return 0


def _test_jira_connection() -> bool:
    """真实探测 Jira：GET /rest/api/3/myself（需认证，200=连通）。"""
    settings = get_settings()
    j = settings.integrations.jira
    if not j.base_url:
        return False
    url = j.base_url.rstrip("/") + "/rest/api/3/myself"
    code = _http_get(url, username=j.username, token=j.api_token)
    return code == 200


def _test_confluence_connection() -> bool:
    """真实探测 Confluence：GET /rest/api/user/current。"""
    settings = get_settings()
    c = settings.integrations.confluence
    if not c.enabled or not c.base_url:
        return False
    url = c.base_url.rstrip("/") + "/rest/api/user/current"
    code = _http_get(url, username=c.username, token=c.api_token)
    return code in (200, 204)


def _test_zentao_connection() -> bool:
    """真实探测禅道：GET 登录页（200/302=连通）。"""
    settings = get_settings()
    z = settings.integrations.zentao
    if not z.enabled or not z.base_url:
        return False
    code = _http_get(z.base_url.rstrip("/") + "/", timeout=5.0)
    return code in (200, 302, 401)
