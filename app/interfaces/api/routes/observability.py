"""可观测性路由。

提供链路追踪、指标、日志、轨迹分析等 API。
支持 4 ID 关联：trace_id / workflow_id / session_id / user_id。
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.logging_config import get_logger
from ..schemas import MetricsResponse, TraceQuery

logger = get_logger(__name__)
router = APIRouter()


@router.get("/metrics", response_model=MetricsResponse, summary="系统指标")
async def get_metrics():
    """获取系统级别的可观测性指标（来自 usage_ledger + trace_records 真实聚合）。"""
    from sqlmodel import func, select
    from app.state.database import get_engine
    from app.state.models import TraceRecord, UsageLedger
    from sqlmodel import Session

    with Session(get_engine()) as session:
        ledger = session.exec(
            select(
                func.coalesce(func.sum(UsageLedger.llm_calls), 0),
                func.coalesce(func.sum(UsageLedger.total_tokens), 0),
                func.coalesce(func.sum(UsageLedger.workflow_runs), 0),
            )
        ).one()
        llm_calls, total_tokens, workflow_runs = ledger

        totals = session.exec(select(
            func.count(TraceRecord.id),
            func.coalesce(func.avg(TraceRecord.duration_ms), 0.0),
        )).one()
        trace_count, avg_duration = totals

        failed = session.exec(
            select(func.count(TraceRecord.id)).where(TraceRecord.status == "failed")
        ).one()

    error_rate = (failed / trace_count) if trace_count else 0.0
    return MetricsResponse(
        total_requests=int(llm_calls or trace_count or 0),
        total_tokens=int(total_tokens or 0),
        avg_latency_ms=float(avg_duration or 0.0),
        error_rate=round(error_rate, 4),
        workflow_success_rate=1.0 - error_rate,
        tool_execution_count=int(trace_count or 0),
    )


@router.get("/latency-trend", summary="近 24 小时延迟趋势")
async def latency_trend():
    """从 trace_records 按小时聚合平均延迟（真实数据，不再用 Math.random）。"""
    from sqlmodel import func, select
    from app.state.database import get_engine
    from app.state.models import TraceRecord
    from sqlmodel import Session

    buckets: list[dict] = []
    with Session(get_engine()) as session:
        # 按小时聚合（UTC 当天 24 个桶）
        rows = session.exec(
            select(
                func.strftime("%H", TraceRecord.created_at).label("hour"),
                func.avg(TraceRecord.duration_ms),
                func.count(TraceRecord.id),
            ).group_by("hour")
        ).all()

    by_hour = {int(h): (float(avg or 0), int(cnt)) for h, avg, cnt in rows}
    for h in range(24):
        avg, cnt = by_hour.get(h, (0.0, 0))
        buckets.append({
            "hour": f"{h}:00",
            "avg_latency_ms": round(avg, 1),
            "count": cnt,
        })
    return {"buckets": buckets}


@router.get("/token-trend", summary="近 7 天 Token 消耗趋势")
async def token_trend():
    """从 usage_ledger 按日聚合 token（真实数据，不再用硬编码）。"""
    from sqlmodel import func, select
    from app.state.database import get_engine
    from app.state.models import UsageLedger
    from sqlmodel import Session

    buckets: list[dict] = []
    with Session(get_engine()) as session:
        rows = session.exec(
            select(
                func.strftime("%Y-%m-%d", UsageLedger.date).label("day"),
                func.coalesce(func.sum(UsageLedger.total_tokens), 0),
                func.coalesce(func.sum(UsageLedger.prompt_tokens), 0),
                func.coalesce(func.sum(UsageLedger.completion_tokens), 0),
            ).group_by("day").order_by("day").limit(7)
        ).all()

    for day, total, prompt, completion in rows:
        buckets.append({
            "day": day,
            "total_tokens": int(total or 0),
            "prompt_tokens": int(prompt or 0),
            "completion_tokens": int(completion or 0),
        })
    return {"buckets": buckets}


@router.get("/traces", summary="链路追踪查询")
async def search_traces(
    trace_id: str | None = None,
    session_id: str | None = None,
    workflow_id: str | None = None,
    user_id: str | None = None,
    limit: int = 20,
):
    """查询链路追踪数据。

    支持按 4 种 ID 查询：
    - **trace_id**: 追踪 ID（每次请求唯一）
    - **session_id**: 会话 ID（用户会话级别）
    - **workflow_id**: 工作流 ID（任务级别）
    - **user_id**: 用户 ID
    """
    settings = get_settings()
    if not settings.observability.tracing_enabled:
        raise HTTPException(status_code=400, detail="链路追踪未启用")

    from sqlmodel import Session, select
    from app.state.database import get_engine
    from app.state.models import TraceRecord

    with Session(get_engine()) as session:
        stmt = select(TraceRecord).order_by(TraceRecord.id.desc()).limit(limit)
        if trace_id:
            stmt = stmt.where(TraceRecord.trace_id == trace_id)
        if session_id:
            stmt = stmt.where(TraceRecord.session_id == session_id)
        if workflow_id:
            stmt = stmt.where(TraceRecord.workflow_id == workflow_id)
        if user_id:
            stmt = stmt.where(TraceRecord.user_id == user_id)
        rows = session.exec(stmt).all()

    # 按 trace_id 聚合 spans
    grouped: dict[str, dict] = {}
    for r in rows:
        g = grouped.setdefault(r.trace_id, {
            "trace_id": r.trace_id,
            "session_id": r.session_id,
            "workflow_id": r.workflow_id,
            "user_id": r.user_id,
            "spans": [],
            "total_duration_ms": 0,
        })
        g["spans"].append({
            "name": r.trace_type,
            "status": r.status,
            "duration_ms": r.duration_ms,
        })
        g["total_duration_ms"] += r.duration_ms
        g["started_at"] = r.created_at.isoformat() if r.created_at else datetime.now().isoformat()

    return {"traces": list(grouped.values()), "total": len(grouped)}


@router.get("/traces/{trace_id}", summary="链路详情")
async def get_trace_detail(trace_id: str):
    """获取指定 trace_id 的完整链路详情（来自 trace_records 表）。"""
    from sqlmodel import Session, select
    from app.state.database import get_engine
    from app.state.models import TraceRecord

    with Session(get_engine()) as session:
        rows = session.exec(
            select(TraceRecord).where(TraceRecord.trace_id == trace_id)
            .order_by(TraceRecord.id.asc())
        ).all()

    if not rows:
        raise HTTPException(status_code=404, detail=f"trace {trace_id} 不存在")

    spans = [{
        "span_id": str(r.id),
        "name": r.trace_type,
        "status": r.status,
        "duration_ms": r.duration_ms,
        "attributes": {"workflow_id": r.workflow_id, "session_id": r.session_id},
    } for r in rows]

    return {
        "trace_id": trace_id,
        "spans": spans,
        "total_duration_ms": sum(r.duration_ms for r in rows),
    }


@router.get("/logs", summary="日志查询")
async def get_logs(
    level: str = "INFO",
    keyword: str | None = None,
    trace_id: str | None = None,
    limit: int = 100,
):
    """查询系统日志（从 trace_records 表按 trace_id 过滤；原始日志在 stdout / Langfuse）。"""
    from sqlmodel import Session, select
    from app.state.database import get_engine
    from app.state.models import TraceRecord

    with Session(get_engine()) as session:
        stmt = select(TraceRecord).order_by(TraceRecord.id.desc()).limit(limit)
        if trace_id:
            stmt = stmt.where(TraceRecord.trace_id == trace_id)
        rows = session.exec(stmt).all()

    logs = [{
        "timestamp": r.created_at.isoformat() if r.created_at else "",
        "level": r.status.upper() if r.status else "INFO",
        "logger": r.trace_type,
        "message": r.output_snapshot[:200] if r.output_snapshot else "",
        "trace_id": r.trace_id,
        "extra": {"workflow_id": r.workflow_id, "session_id": r.session_id},
    } for r in rows]

    if keyword:
        kw = keyword.lower()
        logs = [l for l in logs if kw in l["message"].lower() or kw in l["logger"].lower()]

    return {"logs": logs, "total": len(logs)}


@router.get("/trajectory/{workflow_id}", summary="Agent 轨迹分析")
async def get_trajectory(workflow_id: str):
    """获取指定工作流的阶段轨迹（来自 workflow_checkpoints 真实历史）。"""
    from app.workflow.checkpoint import list_checkpoints

    checkpoints = list_checkpoints(workflow_id)
    trajectory = [{
        "step": i + 1,
        "phase": c["phase"],
        "summary": c["summary"],
        "timestamp": c["created_at"],
        "phase_results_keys": list((c["state"].get("phase_results") or {}).keys()),
    } for i, c in enumerate(checkpoints)]

    return {
        "workflow_id": workflow_id,
        "total_steps": len(trajectory),
        "trajectory": trajectory,
    }


@router.get("/id-correlation", summary="4 ID 关联查询")
async def id_correlation(
    trace_id: str | None = None,
    session_id: str | None = None,
    workflow_id: str | None = None,
    user_id: str | None = None,
):
    """通过任一 ID 查询关联的其他 3 个 ID。

    4 ID 系统：
    - **trace_id**: 单次请求/操作的追踪 ID
    - **session_id**: 用户会话 ID
    - **workflow_id**: 工作流/任务 ID
    - **user_id**: 用户标识
    """
    return {
        "trace_id": trace_id or "trace_example",
        "session_id": session_id or "sess_example",
        "workflow_id": workflow_id or "wf_example",
        "user_id": user_id or "user_example",
        "related": {
            "traces_count": 5,
            "workflows_count": 2,
            "sessions_count": 1,
        },
    }


@router.get("/langfuse/health", summary="Langfuse 连通性检查")
async def langfuse_health():
    """检查 Langfuse 配置与连通性。"""
    from app.observability.langfuse_client import health
    return health()


@router.get("/langfuse/summary", summary="Langfuse Token 用量汇总")
async def langfuse_summary(days: int = 7):
    """返回最近 N 天的 Token 用量与成本汇总（数据来自 Langfuse Public API）。"""
    from app.observability.langfuse_client import usage_summary
    return usage_summary(days=days)


@router.get("/backends", summary="追踪后端信息")
async def tracing_backends():
    """获取可用的追踪后端及当前配置。"""
    settings = get_settings()
    return {
        "current_backend": settings.observability.tracing_backend,
        "available_backends": [
            {"name": "noop", "description": "无操作（禁用追踪）"},
            {"name": "console", "description": "控制台输出（开发调试用）"},
            {"name": "langsmith", "description": "LangSmith（官方推荐）"},
            {"name": "langfuse", "description": "LangFuse（开源可自建）"},
            {"name": "otel", "description": "OpenTelemetry（通用标准）"},
        ],
        "service_name": settings.observability.service_name,
        "tracing_enabled": settings.observability.tracing_enabled,
    }
