"""Demo 资源台账服务。

扫描工作流 phase_results，把外部系统（Jira/Confluence/workspace）创建的对象
落到 demo_resources 表，供 admin 一键清理。
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, Optional

from sqlmodel import Session, select

from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import DemoResource

logger = get_logger(__name__)


def _session() -> Session:
    return Session(get_engine())


def _upsert(
    session: Session,
    *,
    workflow_id: str,
    tenant_id: Optional[int],
    resource_type: str,
    external_id: str,
    url: str = "",
    summary: str = "",
) -> None:
    """幂等写入：同一 workflow_id + resource_type + external_id 只留一条。"""
    if not external_id:
        return
    existing = session.exec(
        select(DemoResource).where(
            DemoResource.workflow_id == workflow_id,
            DemoResource.resource_type == resource_type,
            DemoResource.external_id == external_id,
        )
    ).first()
    if existing:
        return
    session.add(DemoResource(
        workflow_id=workflow_id,
        tenant_id=tenant_id,
        resource_type=resource_type,
        external_id=external_id,
        url=url,
        summary=summary,
    ))


def record_workflow_resources(
    workflow_id: str,
    phase_results: dict[str, Any],
    tenant_id: Optional[int] = None,
) -> int:
    """扫描 phase_results，把外部资源写入台账。返回新增条数。"""
    added = 0
    with _session() as session:
        # 1. Jira issues（story + subtask）
        jira = phase_results.get("jira_creation", {}) or {}
        if not jira.get("error"):
            for story in jira.get("stories", []) or []:
                key = story.get("key", "")
                if key:
                    _upsert(
                        session,
                        workflow_id=workflow_id,
                        tenant_id=tenant_id,
                        resource_type="jira_issue",
                        external_id=key,
                        url=story.get("url", ""),
                        summary=story.get("summary", "")[:200],
                    )
                    added += 1
                for sub in story.get("subtasks", []) or []:
                    sub_key = sub.get("key", "")
                    if sub_key:
                        _upsert(
                            session,
                            workflow_id=workflow_id,
                            tenant_id=tenant_id,
                            resource_type="jira_issue",
                            external_id=sub_key,
                            url=sub.get("url", f"https://lchang.atlassian.net/browse/{sub_key}"),
                            summary=sub.get("summary", "")[:200],
                        )
                        added += 1

        # 2. Confluence 需求文档页
        req_doc = phase_results.get("requirement_doc", {}) or {}
        page_id = req_doc.get("page_id", "")
        if page_id and not req_doc.get("error"):
            _upsert(
                session,
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                resource_type="confluence_page",
                external_id=str(page_id),
                url=req_doc.get("url", ""),
                summary=req_doc.get("title", "")[:200],
            )
            added += 1

        # 3. Confluence 报告页（从 url 里解析 pageId）
        report = phase_results.get("report", {}) or {}
        report_url = report.get("url", "") or ""
        if report_url and report.get("success"):
            m = re.search(r"pageId=(\d+)", report_url)
            if m:
                report_page_id = m.group(1)
                _upsert(
                    session,
                    workflow_id=workflow_id,
                    tenant_id=tenant_id,
                    resource_type="confluence_page",
                    external_id=report_page_id,
                    url=report_url,
                    summary=f"报告页 (workflow {workflow_id})",
                )
                added += 1

        # 4. workspace 目录
        ws_dir = f"./workspace/{workflow_id}"
        if os.path.isdir(ws_dir):
            _upsert(
                session,
                workflow_id=workflow_id,
                tenant_id=tenant_id,
                resource_type="workspace_dir",
                external_id=workflow_id,
                url=ws_dir,
                summary=f"工作目录 {ws_dir}",
            )
            added += 1

        session.commit()
    if added:
        logger.info(f"[DemoResource] {workflow_id} 新增 {added} 条资源台账")
    return added


def list_resources(
    tenant_id: Optional[int] = None,
    workflow_id: Optional[str] = None,
    include_deleted: bool = False,
) -> list[dict[str, Any]]:
    """列出台账记录。"""
    with _session() as session:
        stmt = select(DemoResource)
        if not include_deleted:
            stmt = stmt.where(DemoResource.deleted == False)  # noqa: E712
        if tenant_id is not None:
            stmt = stmt.where(DemoResource.tenant_id == tenant_id)
        if workflow_id:
            stmt = stmt.where(DemoResource.workflow_id == workflow_id)
        rows = session.exec(stmt.order_by(DemoResource.created_at.desc())).all()
        return [
            {
                "id": r.id,
                "workflow_id": r.workflow_id,
                "tenant_id": r.tenant_id,
                "resource_type": r.resource_type,
                "external_id": r.external_id,
                "url": r.url,
                "summary": r.summary,
                "deleted": r.deleted,
                "delete_error": r.delete_error,
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "deleted_at": r.deleted_at.isoformat() if r.deleted_at else "",
            }
            for r in rows
        ]


def cleanup_tenant(tenant_id: int, dry_run: bool = False) -> dict[str, Any]:
    """清理指定租户在外部系统创建的所有资源。

    - Jira issue：调用 delete_issue
    - Confluence page：调用 delete_page
    - workspace_dir：rm -rf
    - Langfuse：暂不支持（没有 API key 调用；如需清理可手动在 Langfuse UI 操作）
    """
    report = {"jira": {"deleted": 0, "failed": 0, "errors": []},
              "confluence": {"deleted": 0, "failed": 0, "errors": []},
              "workspace": {"deleted": 0, "failed": 0, "errors": []},
              "dry_run": dry_run}

    with _session() as session:
        rows = session.exec(
            select(DemoResource).where(
                DemoResource.tenant_id == tenant_id,
                DemoResource.deleted == False,  # noqa: E712
            )
        ).all()

        # 懒加载客户端
        jira_client = None
        confluence_client = None

        for r in rows:
            if dry_run:
                report.setdefault("planned", []).append(
                    f"{r.resource_type}:{r.external_id}"
                )
                continue

            try:
                if r.resource_type == "jira_issue":
                    if jira_client is None:
                        from app.integrations.jira_client import JiraClient
                        jira_client = JiraClient()
                    jira_client.delete_issue(r.external_id)
                    report["jira"]["deleted"] += 1

                elif r.resource_type == "confluence_page":
                    if confluence_client is None:
                        from app.integrations.confluence_client import ConfluenceClient
                        confluence_client = ConfluenceClient()
                    confluence_client.delete_page(r.external_id)
                    report["confluence"]["deleted"] += 1

                elif r.resource_type == "workspace_dir":
                    import shutil
                    target = f"./workspace/{r.external_id}"
                    if os.path.isdir(target):
                        shutil.rmtree(target)
                    report["workspace"]["deleted"] += 1

                r.deleted = True
                r.deleted_at = datetime.utcnow()
                r.delete_error = ""
                session.add(r)

            except Exception as e:
                r.delete_error = str(e)
                session.add(r)
                bucket = report.get(r.resource_type.replace("issue", "").replace("_page", "").replace("_dir", ""), report["jira"])
                bucket["failed"] += 1
                bucket["errors"].append(f"{r.external_id}: {e}")
                logger.warning(f"[DemoResource] 删除 {r.resource_type}:{r.external_id} 失败: {e}")

        session.commit()

    # 关闭客户端
    for c in (jira_client, confluence_client):
        try:
            if c:
                c.close()
        except Exception:
            pass

    return report
