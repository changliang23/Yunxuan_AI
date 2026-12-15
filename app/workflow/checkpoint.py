"""工作流 checkpoint：每阶段序列化状态、崩溃/中断后续跑、上下文压缩。

设计要点（借鉴 harness 的 checkpoint 与 context compaction）：
- 每个 phase 完成后把 WorkflowContext 全量写入 workflow_checkpoints 表；
- 续跑时取该 workflow_id 的最新 checkpoint 重建上下文，跳过已完成 phase；
- 老 phase 的大块字段（如 content_html）在阶段切换时被压缩成摘要，
  防止 phase_results 无限膨胀挤占 LLM 上下文窗口。
"""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import Session, select

from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import WorkflowCheckpoint

logger = get_logger(__name__)

# ---- 上下文压缩：这些字段只保留摘要，丢弃大块原文 ----
_COMPACT_DROP_KEYS = {"content_html", "description", "body", "markdown", "raw_text"}
_COMPACT_SUMMARY_LEN = 200


def _summarize(value: Any) -> str:
    """把任意值截断成一行摘要。"""
    try:
        s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    except Exception:
        s = str(value)
    s = s.replace("\n", " ").strip()
    return s[:_COMPACT_SUMMARY_LEN] + ("…" if len(s) > _COMPACT_SUMMARY_LEN else "")


def compact_state(state: dict[str, Any]) -> dict[str, Any]:
    """对 phase_results 做原地压缩（返回同一 dict）。

    规则：
    - 已完成 phase 的结果里，大块文本字段替换为 "<...: 摘要>"；
    - 结构化字段（id / url / count / 错误）原样保留，供下游引用。
    - 最新一个 phase 的结果不动（下游阶段马上要用）。
    """
    phase_results = state.get("phase_results") or {}
    # 找到当前 phase，它前面的都视为"老 phase"可压缩
    current = state.get("current_phase")
    phases_seen: list[str] = []
    for phase_name, result in phase_results.items():
        if phase_name == current:
            break
        phases_seen.append(phase_name)

    for phase_name in phases_seen:
        result = phase_results.get(phase_name)
        if not isinstance(result, dict):
            continue
        if result.get("_compacted"):
            continue
        compacted = False
        for key in list(result.keys()):
            if key in _COMPACT_DROP_KEYS:
                result[f"_{key}_summary"] = _summarize(result[key])
                result[key] = f"<{key} 已压缩: {result[f'_{key}_summary'][:80]}>"
                compacted = True
        if compacted:
            result["_compacted"] = True
    return state


def snapshot(ctx: Any, *, summary: str = "") -> None:
    """把 WorkflowContext 写入 checkpoint 表。失败仅记日志，不阻断主流程。"""
    try:
        state = ctx.to_dict()
        compact_state(state)
        with Session(get_engine()) as session:
            row = WorkflowCheckpoint(
                workflow_run_id=None,  # 通过 state_json 里的 workflow_id 关联
                phase=state.get("current_phase", ""),
                state_json=json.dumps(state, ensure_ascii=False),
                summary=summary or f"phase={state.get('current_phase')}",
            )
            session.add(row)
            session.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[Checkpoint] 快照失败: {e}")


def load_latest(workflow_id: str) -> dict[str, Any] | None:
    """读取该 workflow_id 的最新 checkpoint，返回 state dict。"""
    with Session(get_engine()) as session:
        stmt = select(WorkflowCheckpoint).order_by(WorkflowCheckpoint.id.desc())
        for row in session.exec(stmt).all():
            try:
                state = json.loads(row.state_json)
            except Exception:
                continue
            if state.get("workflow_id") == workflow_id:
                return state
    return None


def list_checkpoints(workflow_id: str) -> list[dict[str, Any]]:
    """列出该工作流的全部 checkpoint（按时间正序）。"""
    out: list[dict[str, Any]] = []
    with Session(get_engine()) as session:
        for row in session.exec(select(WorkflowCheckpoint)).all():
            try:
                state = json.loads(row.state_json)
            except Exception:
                continue
            if state.get("workflow_id") == workflow_id:
                out.append({
                    "id": row.id,
                    "phase": row.phase,
                    "summary": row.summary,
                    "created_at": row.created_at.isoformat() if row.created_at else "",
                    "state": state,
                })
    return out
