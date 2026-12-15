"""用量台账与配额。

- record(): 按租户按日累计 token / 成本 / 工作流次数
- check_quota(): 每月配额检查，超阈值抛出 QuotaExceededError
"""

from __future__ import annotations

from datetime import datetime

from sqlmodel import Session, select

from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import Tenant, UsageLedger

logger = get_logger(__name__)


class QuotaExceededError(Exception):
    """租户用量超配额，工作流自动挂起。"""


def record(
    tenant_id: int,
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_usd: float = 0.0,
    workflow_run: bool = False,
    llm_calls: int = 0,
) -> None:
    """累计当日用量。同日同租户合并到一行。"""
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    with Session(get_engine()) as session:
        row = session.exec(
            select(UsageLedger).where(
                UsageLedger.tenant_id == tenant_id,
                UsageLedger.date == today,
            )
        ).first()
        if row is None:
            row = UsageLedger(tenant_id=tenant_id, date=today)
        row.prompt_tokens += prompt_tokens
        row.completion_tokens += completion_tokens
        row.total_tokens += prompt_tokens + completion_tokens
        row.cost_usd += cost_usd
        row.llm_calls += llm_calls
        if workflow_run:
            row.workflow_runs += 1
        session.add(row)
        session.commit()


def _month_to_date_tokens(session: Session, tenant_id: int) -> int:
    """本月 1 号至今累计 token。"""
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = session.exec(
        select(UsageLedger).where(
            UsageLedger.tenant_id == tenant_id,
            UsageLedger.date >= month_start,
        )
    ).all()
    return sum(r.total_tokens for r in rows)


def _month_to_date_workflows(session: Session, tenant_id: int) -> int:
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = session.exec(
        select(UsageLedger).where(
            UsageLedger.tenant_id == tenant_id,
            UsageLedger.date >= month_start,
        )
    ).all()
    return sum(r.workflow_runs for r in rows)


def check_quota(tenant_id: int) -> None:
    """检查租户当月配额，超阈值抛 QuotaExceededError。

    配额来自 Tenant.monthly_token_quota / monthly_workflow_quota，0 = 不限。
    """
    with Session(get_engine()) as session:
        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            return
        if tenant.monthly_token_quota > 0:
            used = _month_to_date_tokens(session, tenant_id)
            if used >= tenant.monthly_token_quota:
                raise QuotaExceededError(
                    f"租户 token 配额已用尽：本月已用 {used}，配额 {tenant.monthly_token_quota}"
                )
        if tenant.monthly_workflow_quota > 0:
            used = _month_to_date_workflows(session, tenant_id)
            if used >= tenant.monthly_workflow_quota:
                raise QuotaExceededError(
                    f"租户工作流配额已用尽：本月已跑 {used}，配额 {tenant.monthly_workflow_quota}"
                )


def summary(tenant_id: int, days: int = 30) -> dict:
    """近 N 天用量汇总。"""
    from datetime import timedelta
    cutoff = datetime.utcnow() - timedelta(days=days)
    with Session(get_engine()) as session:
        rows = session.exec(
            select(UsageLedger).where(
                UsageLedger.tenant_id == tenant_id,
                UsageLedger.date >= cutoff,
            )
        ).all()
        return {
            "days": days,
            "total_tokens": sum(r.total_tokens for r in rows),
            "total_cost_usd": round(sum(r.cost_usd for r in rows), 4),
            "workflow_runs": sum(r.workflow_runs for r in rows),
            "llm_calls": sum(r.llm_calls for r in rows),
            "daily": [
                {
                    "date": r.date.date().isoformat(),
                    "tokens": r.total_tokens,
                    "cost": round(r.cost_usd, 4),
                    "workflows": r.workflow_runs,
                }
                for r in rows
            ],
        }
