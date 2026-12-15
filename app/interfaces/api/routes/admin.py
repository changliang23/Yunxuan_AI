"""Admin 管理路由。

仅 admin 角色可调用：
- 列出 demo 租户在外部系统创建的资源（Jira/Confluence/workspace）
- 一键清理 demo 租户的外部资源
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.interfaces.api.routes.auth import UserInfo, require_admin
from app.logging_config import get_logger
from app.tenant.demo_resource_service import cleanup_tenant, list_resources
from app.tenant.config_service import get_tenant_id

logger = get_logger(__name__)
router = APIRouter()


class CleanupRequest(BaseModel):
    tenant_id: Optional[int] = None  # 缺省为 demo 租户
    dry_run: bool = False


@router.get("/demo/resources", summary="列出 demo 租户创建的外部资源（admin）")
async def admin_list_demo_resources(
    tenant_id: Optional[int] = None,
    workflow_id: Optional[str] = None,
    include_deleted: bool = False,
    _: UserInfo = Depends(require_admin),
):
    """列出台账记录。"""
    tid = tenant_id or get_tenant_id()
    rows = list_resources(tenant_id=tid, workflow_id=workflow_id, include_deleted=include_deleted)
    return {"total": len(rows), "items": rows}


@router.post("/demo/cleanup", summary="清理 demo 租户的外部资源（admin）")
async def admin_cleanup_demo(
    body: CleanupRequest,
    _: UserInfo = Depends(require_admin),
):
    """删除 demo 租户在 Jira/Confluence 创建的对象，并清空 workspace 目录。

    - dry_run=true 只返回计划，不实际删除
    """
    tid = body.tenant_id or get_tenant_id()
    logger.info(f"[Admin] 清理 tenant_id={tid} 的外部资源 (dry_run={body.dry_run})")
    report = cleanup_tenant(tid, dry_run=body.dry_run)
    return {"tenant_id": tid, **report}
