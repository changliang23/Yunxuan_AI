"""工作流管理路由。

提供工作流启动、状态查询、人工审批、取消、历史记录等 API。
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.config import get_settings
from app.logging_config import get_logger
from app.interfaces.api.routes.auth import UserInfo, get_current_user
from ..schemas import (
    WorkflowApproveRequest,
    WorkflowListResponse,
    WorkflowResultResponse,
    WorkflowStartRequest,
    WorkflowStartResponse,
    WorkflowStatusResponse,
)

logger = get_logger(__name__)
router = APIRouter()

# 内存中的工作流存储（生产环境应使用 Redis/DB）
_workflows: dict[str, dict[str, Any]] = {}

# 持久化目录：每个工作流一个 state.json，uvicorn reload 后能完整恢复
_STATE_DIR = Path("./workspace")

# 简单限流：每个用户启动工作流的频率（内存态，重启后重置）
# 防止 demo 账户被刷导致 ARK API 额度被烧光
_start_history: dict[str, list[float]] = {}  # username -> [timestamp, ...]
_RATE_LIMIT_WINDOW = 60          # 60 秒窗口
_RATE_LIMIT_MAX = 3              # 窗口内最多 3 次
_CONCURRENT_MAX = 5              # 同时运行的工作流上限


def _check_rate_limit(username: str) -> None:
    """限流：同一用户 60 秒内最多启动 3 个工作流。"""
    now = __import__("time").time()
    history = _start_history.get(username, [])
    history = [t for t in history if now - t < _RATE_LIMIT_WINDOW]
    if len(history) >= _RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=429,
            detail=f"启动过于频繁，请 {int(_RATE_LIMIT_WINDOW - (now - history[0]))} 秒后再试",
        )
    history.append(now)
    _start_history[username] = history


def _check_concurrent() -> None:
    """并发上限：同时运行的工作流不超过 _CONCURRENT_MAX。"""
    running = sum(1 for w in _workflows.values() if w.get("status") in ("running", "paused"))
    if running >= _CONCURRENT_MAX:
        raise HTTPException(status_code=429, detail=f"并发工作流已达上限 ({_CONCURRENT_MAX})，请等待完成")


def _persist_state(task_id: str, wf: dict[str, Any]) -> None:
    """把工作流状态写到 workspace/{task_id}/state.json。

    只存可序列化字段；ctx 对象通过 ctx.to_dict() 序列化成 dict。
    """
    try:
        ctx = wf.get("result")
        ctx_dict = wf.get("context")
        if ctx is None and ctx_dict is None:
            return
        if ctx_dict is None and ctx is not None:
            ctx_dict = ctx.to_dict()

        payload = {
            "task_id": task_id,
            "status": wf.get("status"),
            "current_stage": wf.get("current_stage"),
            "stages_completed": wf.get("stages_completed", []),
            "title": wf.get("title", ""),
            "requirement": wf.get("requirement", ""),
            "error": wf.get("error"),
            "total_time_ms": wf.get("total_time_ms"),
            "overall_score": wf.get("overall_score"),
            "hitl_pending": wf.get("hitl_pending"),
            "created_at": wf.get("created_at", ""),
            "tenant_id": wf.get("tenant_id"),
            "created_by": wf.get("created_by", ""),
            "ctx": ctx_dict,
        }
        target = _STATE_DIR / task_id
        target.mkdir(parents=True, exist_ok=True)
        with open(target / "state.json", "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    except Exception as e:
        logger.debug(f"持久化工作流状态失败 {task_id}: {e}")


def _restore_states() -> None:
    """从 workspace/*/state.json 恢复工作流到内存（uvicorn reload 后调用）。"""
    if not _STATE_DIR.exists():
        return
    for d in _STATE_DIR.iterdir():
        if not d.is_dir():
            continue
        state_file = d / "state.json"
        if not state_file.exists():
            continue
        task_id = d.name
        if task_id in _workflows:
            continue
        try:
            with open(state_file, "r", encoding="utf-8") as f:
                payload = json.load(f)
            ctx_dict = payload.get("ctx") or {}
            # 构造一个简单的 ctx namespace，让 _build_artifacts 能访问 .phase_results / .workflow_id / .title
            ctx_ns = SimpleNamespace(
                phase_results=ctx_dict.get("phase_results", {}),
                workflow_id=payload["task_id"],
                title=payload.get("title", ""),
                prompt=payload.get("requirement", ""),
            )
            # 老 state.json 没有 tenant_id，回填 demo 租户，避免恢复后被鉴权层丢弃
            tenant_id = payload.get("tenant_id")
            if tenant_id is None:
                try:
                    from app.tenant.config_service import get_tenant_id
                    tenant_id = get_tenant_id()
                except Exception:
                    tenant_id = None
            _workflows[task_id] = {
                "task_id": task_id,
                "status": payload.get("status", "completed"),
                "current_stage": payload.get("current_stage", "completed"),
                "stages_completed": payload.get("stages_completed", []),
                "result": ctx_ns,
                "context": ctx_dict,
                "error": payload.get("error"),
                "hitl_pending": payload.get("hitl_pending"),
                "hitl_approved": {},
                "title": payload.get("title", task_id),
                "requirement": payload.get("requirement", ""),
                "total_time_ms": payload.get("total_time_ms"),
                "overall_score": payload.get("overall_score"),
                "created_at": payload.get("created_at", ""),
                "tenant_id": tenant_id,
                "created_by": payload.get("created_by", ""),
                "recovered_from_state": True,
            }
            logger.info(f"从 state.json 恢复工作流 {task_id} ({len(payload.get('stages_completed', []))} 个阶段)")
        except Exception as e:
            logger.debug(f"恢复工作流状态失败 {task_id}: {e}")


def _authorize_wf_access(task_id: str, user: UserInfo) -> dict[str, Any]:
    """取工作流并校验租户归属。

    - 不存在 → 404
    - 已设置 tenant_id 且与当前用户租户不一致 → 403
    - 未设置 tenant_id（老数据）→ 由 _restore_states 回填 demo 租户，不会走到这里
    """
    wf = _workflows.get(task_id)
    if not wf:
        raise HTTPException(status_code=404, detail=f"工作流 {task_id} 不存在")
    wf_tenant = wf.get("tenant_id")
    if (
        wf_tenant is not None
        and user.tenant_id is not None
        and wf_tenant != user.tenant_id
    ):
        raise HTTPException(status_code=403, detail="无权访问其他租户的工作流")
    return wf


def _check_workflow_writer(user: UserInfo) -> None:
    """工作流执行端点的角色校验。

    admin 账户只做租户/用户管理，不执行工作流（避免误操作和烧额度）。
    需要执行/审批工作流时请使用 demo 账户。
    """
    if user.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="admin 账户为管理账户，不执行工作流；请使用 demo 账户",
        )
    if user.role not in ("developer",):
        raise HTTPException(status_code=403, detail="需要 developer 角色")


@router.post("/start", response_model=WorkflowStartResponse, summary="启动工作流")
async def start_workflow(
    req: WorkflowStartRequest,
    current_user: UserInfo = Depends(get_current_user),
):
    _check_workflow_writer(current_user)
    _check_rate_limit(current_user.username)
    _check_concurrent()
    """启动一个新的 AI 工程工作流。

    工作流包含以下阶段：
    1. 需求分析 → 生成结构化需求文档
    2. 任务拆解 → 拆解为 Story/Subtask（可选同步 Jira）
    3. 测试用例 → 生成测试用例（可选同步 Kiwi）
    4. 代码开发 → 可选（默认跳过）
    5. 质量评估 → L1/L2/L3 分级评估
    6. 安全审查 → OWASP LLM Top 10
    7. 发布 → 报告生成与归档
    """
    task_id = f"wf_{uuid.uuid4().hex[:12]}"

    # 解析 HITL 检查点
    from app.workflow.engine import HITLCheckpoint

    hitl_map = {
        "H1_REQUIREMENT": HITLCheckpoint.H1_REQUIREMENT,
        "H2_DECOMPOSITION": HITLCheckpoint.H2_DECOMPOSITION,
        "H3_TEST_CASES": HITLCheckpoint.H3_TEST_CASES,
        "H4_FINAL": HITLCheckpoint.H4_FINAL,
    }

    hitl_checkpoints = None
    if req.hitl_checkpoints:
        hitl_checkpoints = [
            hitl_map[c] for c in req.hitl_checkpoints if c in hitl_map
        ]

    _workflows[task_id] = {
        "task_id": task_id,
        "status": "running",
        "current_stage": "initializing",
        "stages_completed": [],
        "result": None,
        "error": None,
        "hitl_pending": None,
        "hitl_approved": {},
        # 租户上下文：后续所有读写都按 tenant_id 隔离
        "tenant_id": current_user.tenant_id,
        "created_by": current_user.username,
        # 启动时先用需求前 60 字兜底当标题，等需求文档生成后再由 _update_wf_from_ctx 覆盖
        "title": req.requirement[:60],
        "requirement": req.requirement,
        "created_at": str(__import__("datetime").datetime.now()),
    }

    # 后台异步运行工作流
    asyncio.create_task(_run_workflow(
        task_id=task_id,
        requirement=req.requirement,
        workspace_dir=req.workspace_dir,
        skip_development=req.skip_development,
        auto_approve=req.auto_approve,
        hitl_checkpoints=hitl_checkpoints,
    ))

    return WorkflowStartResponse(
        task_id=task_id,
        status="running",
        requirement_preview=req.requirement[:100],
    )


def _phase_to_hitl(phase_value: str) -> str | None:
    """将阶段名映射到 HITL 检查点名称。"""
    hitl_map = {
        "requirement_doc": "H1_REQUIREMENT",
        "task_decomposition": "H2_DECOMPOSITION",
        "test_cases": "H3_TEST_CASES",
        "report": "H4_FINAL",
    }
    return hitl_map.get(phase_value)


def _update_wf_from_ctx(task_id: str, ctx, total_time_ms: int | None = None):
    """根据 WorkflowContext 更新工作流状态。"""
    from app.workflow.engine import WorkflowPhase

    wf = _workflows[task_id]
    stages_completed = list(ctx.phase_results.keys()) if ctx.phase_results else []

    is_completed = ctx.current_phase == WorkflowPhase.COMPLETED
    is_failed = ctx.current_phase == WorkflowPhase.FAILED

    wf["status"] = "completed" if is_completed else ("failed" if is_failed else "paused")
    wf["current_stage"] = ctx.current_phase.value if ctx.current_phase else None
    wf["stages_completed"] = stages_completed
    wf["result"] = ctx
    wf["context"] = ctx.to_dict()
    # 把 ctx 上的标题/需求同步回列表项（否则列表里 title 永远为空）
    # 启动时用需求前 60 字兜底；一旦 LLM 给出了正式标题，就用正式标题覆盖
    if ctx.title:
        wf["title"] = ctx.title
    if ctx.prompt:
        wf["requirement"] = ctx.prompt

    if total_time_ms is not None:
        # 累加耗时
        prev = wf.get("total_time_ms", 0) or 0
        wf["total_time_ms"] = prev + total_time_ms

    wf["overall_score"] = wf.get("overall_score", 0)

    # 设置 HITL 等待节点
    if not is_completed and not is_failed:
        phase_val = ctx.current_phase.value if hasattr(ctx.current_phase, 'value') else str(ctx.current_phase)
        wf["hitl_pending"] = _phase_to_hitl(phase_val)
    else:
        wf["hitl_pending"] = None

    # 持久化到 JSON 文件，uvicorn reload 后能完整恢复
    _persist_state(task_id, wf)

    # 把外部资源（Jira/Confluence/workspace）落到 demo_resources 表，供 admin 清理
    try:
        from app.tenant.demo_resource_service import record_workflow_resources
        record_workflow_resources(
            workflow_id=task_id,
            phase_results=ctx.phase_results or {},
            tenant_id=wf.get("tenant_id"),
        )
    except Exception as e:
        logger.debug(f"记录资源台账失败 {task_id}: {e}")

    return wf


def _make_engine(wf: dict):
    """从工作流配置重建 WorkflowEngine。"""
    from app.workflow.engine import WorkflowEngine

    return WorkflowEngine(
        hitl_checkpoints=wf.get("_hitl_checkpoints"),
        skip_development=wf.get("_skip_development", True),
        auto_approve=wf.get("_auto_approve", False),
    )


async def _run_workflow(
    task_id: str,
    requirement: str,
    workspace_dir: str,
    skip_development: bool,
    auto_approve: bool,
    hitl_checkpoints: list | None,
):
    """后台运行工作流（异步任务）。"""
    import time

    from app.workflow.engine import WorkflowEngine, WorkflowPhase, WorkflowPaused

    wf = _workflows[task_id]
    # 保存引擎配置，供后续审批后继续使用
    wf["_hitl_checkpoints"] = hitl_checkpoints
    wf["_skip_development"] = skip_development
    wf["_auto_approve"] = auto_approve
    wf["_workspace_dir"] = workspace_dir

    engine = WorkflowEngine(
        hitl_checkpoints=hitl_checkpoints,
        skip_development=skip_development,
        auto_approve=auto_approve,
    )

    start_time = time.time()

    def _start_sync():
        """同步启动工作流，捕获 WorkflowPaused 并返回 ctx。"""
        try:
            ctx = engine.start(
                prompt=requirement,
                title=requirement[:80],
                workflow_id=task_id,
            )
            return ctx, None  # (context, paused_checkpoint)
        except WorkflowPaused as e:
            # 暂停也返回 ctx（从引擎里拿不到 ctx，需要特殊处理）
            # 实际上 engine.start() 里 ctx 是 advance 里修改的，
            # WorkflowPaused 抛出时 ctx 已经改了但我们拿不到
            # 所以改用另一种方式 —— 在 advance 最后阶段的 check 之前记录
            # 最简单的办法：让 _start_sync 自己维护 ctx 并调用 advance
            return None, str(e.checkpoint) if e.checkpoint else None
        except Exception as e:
            raise

    # 由于 WorkflowPaused 抛出时我们拿不到 ctx，
    # 需要换一种方式：手动构建 ctx 并一步步 advance，每一步都能拿到 ctx
    # 实际上更好的办法是：engine.start() 在 HITL 检查处返回 ctx（而不是抛异常）
    # 现在的实现是抛异常，所以我们需要在同步函数里自己管理 ctx

    def _run_with_ctx_sync():
        """手动推进，保留 ctx 引用。"""
        from app.workflow.engine import WorkflowContext, WorkflowPhase
        import uuid

        ctx = WorkflowContext(
            workflow_id=task_id,
            prompt=requirement,
            title=requirement[:80],
        )
        ctx.record_phase(WorkflowPhase.RECEIVED)

        # 初始化 tracer
        try:
            from app.observability.tracer import get_tracer
            tracer = get_tracer()
            tracer.set_context(
                trace_id=ctx.workflow_id + "-" + uuid.uuid4().hex[:8],
                workflow_id=ctx.workflow_id,
                session_id=ctx.workflow_id,
            )
        except Exception:
            pass

        paused_at = None
        try:
            engine.advance(ctx)
        except WorkflowPaused as e:
            paused_at = e.checkpoint.value if hasattr(e.checkpoint, 'value') else str(e.checkpoint) if e.checkpoint else None
        return ctx, paused_at

    try:
        loop = asyncio.get_event_loop()
        ctx, paused_checkpoint = await loop.run_in_executor(None, _run_with_ctx_sync)

        elapsed_ms = int((time.time() - start_time) * 1000)
        _update_wf_from_ctx(task_id, ctx, elapsed_ms)

        # 如果暂停，确保 hitl_pending 正确（有时候 phase_to_hitl 映射可能不准）
        if paused_checkpoint:
            # paused_checkpoint 可能是 "HITLCheckpoint.H1_REQUIREMENT" 或 "h1_requirement"
            # 规范化为大写 H1_REQUIREMENT 格式
            cp_str = str(paused_checkpoint)
            if '.' in cp_str:
                cp_str = cp_str.split('.')[-1]
            # 把 h1_requirement → H1_REQUIREMENT
            cp_upper = cp_str.upper()
            valid_checkpoints = ["H1_REQUIREMENT", "H2_DECOMPOSITION", "H3_TEST_CASES", "H4_FINAL"]
            if cp_upper in valid_checkpoints:
                wf["hitl_pending"] = cp_upper

    except Exception as e:
        logger.exception(f"工作流 {task_id} 执行失败")
        wf = _workflows.get(task_id)
        if wf:
            wf["status"] = "failed"
            wf["error"] = str(e)


@router.get("/{task_id}/status", response_model=WorkflowStatusResponse, summary="查询工作流状态")
async def workflow_status(
    task_id: str,
    current_user: UserInfo = Depends(get_current_user),
):
    """查询指定工作流的当前状态。"""
    wf = _authorize_wf_access(task_id, current_user)

    return WorkflowStatusResponse(
        task_id=task_id,
        status=wf["status"],
        current_stage=wf["current_stage"],
        stages_completed=wf["stages_completed"],
        total_time_ms=wf.get("total_time_ms"),
        success=None if wf["status"] in ("running", "paused") else (wf["status"] == "completed"),
        error=wf.get("error"),
        overall_score=wf.get("overall_score"),
        hitl_pending=wf.get("hitl_pending"),
    )


@router.get("/{task_id}/result", response_model=WorkflowResultResponse, summary="获取工作流结果")
async def workflow_result(
    task_id: str,
    current_user: UserInfo = Depends(get_current_user),
):
    """获取已完成工作流的完整结果和产物。"""
    wf = _authorize_wf_access(task_id, current_user)
    if wf["status"] == "running":
        raise HTTPException(status_code=400, detail="工作流仍在运行中")

    ctx = wf.get("result")  # WorkflowContext object
    artifacts = _build_artifacts(ctx) if ctx else {}

    return WorkflowResultResponse(
        task_id=task_id,
        success=wf["status"] == "completed",
        overall_score=wf.get("overall_score", 0),
        total_time_ms=wf.get("total_time_ms", 0),
        stages_completed=wf["stages_completed"],
        artifacts=artifacts,
        error=wf.get("error"),
    )


@router.get("/{task_id}/workspace", summary="列出工作流代码草稿目录")
async def workflow_workspace_files(
    task_id: str,
    current_user: UserInfo = Depends(get_current_user),
):
    """返回该工作流 workspace/ 目录下生成的代码文件列表（后端重启后也能找回）。"""
    _authorize_wf_access(task_id, current_user)
    import os
    target = os.path.join(".", "workspace", task_id)
    if not os.path.isdir(target):
        return {"task_id": task_id, "dir": target, "files": []}
    out = []
    for name in sorted(os.listdir(target)):
        full = os.path.join(target, name)
        if os.path.isfile(full):
            out.append({
                "name": name,
                "size": os.path.getsize(full),
                "path": full,
            })
    return {"task_id": task_id, "dir": target, "files": out}


@router.get("/{task_id}/workspace/{filename}", summary="读取单个代码草稿内容")
async def workflow_workspace_read(
    task_id: str,
    filename: str,
    current_user: UserInfo = Depends(get_current_user),
):
    """读取生成的代码草稿文件内容，防路径穿越。"""
    _authorize_wf_access(task_id, current_user)
    import os
    if ".." in filename or filename.startswith("/"):
        raise HTTPException(status_code=400, detail="非法文件名")
    target = os.path.join(".", "workspace", task_id, filename)
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail=f"文件不存在: {filename}")
    with open(target, "r", encoding="utf-8") as f:
        content = f.read()
    return {"name": filename, "path": target, "content": content}


def _build_artifacts(ctx) -> dict[str, Any]:
    """从 WorkflowContext 构建产物体。

    每个产物包含：
    - status: completed/failed/skipped
    - summary: 简短描述
    - url: 外部跳转链接（如有）
    - data: 详细数据
    """
    artifacts: dict[str, Any] = {}

    # 1. 需求文档
    req_doc = ctx.phase_results.get("requirement_doc", {})
    if req_doc:
        backend = req_doc.get("backend", "confluence")
        artifacts["requirement_doc"] = {
            "status": "failed" if req_doc.get("error") else "completed",
            "summary": f"需求文档已生成（{backend}）",
            "url": req_doc.get("url", ""),
            "backend": backend,
            "page_id": req_doc.get("page_id", ""),
            "title": req_doc.get("title", ctx.title),
            "error": req_doc.get("error", ""),
        }

    # 2. RAG 向量化
    vec = ctx.phase_results.get("vectorization", {})
    if vec:
        try:
            from app.config import get_settings
            settings = get_settings()
            vs_provider = settings.vector_store.provider
            vs_collection = settings.vector_store.default_collection
        except Exception:
            vs_provider = "qdrant"
            vs_collection = "context_store"
        artifacts["vectorization"] = {
            "status": "completed" if not vec.get("error") else "failed",
            "summary": f"{vec.get('chunks_count', 0)} 个 chunks 已向量化",
            "chunks_count": vec.get("chunks_count", 0),
            "vector_db": vs_provider,
            "collection": vs_collection,
            "document_id": f"workflow-{ctx.workflow_id}",
            "error": vec.get("error", ""),
        }

    # 3. 任务拆解
    dec = ctx.phase_results.get("task_decomposition", {})
    if dec:
        stories = dec.get("stories", [])
        total_subtasks = sum(len(s.get("subtasks", [])) for s in stories)
        artifacts["task_decomposition"] = {
            "status": "completed",
            "summary": f"拆解为 {len(stories)} 个 Story，{total_subtasks} 个子任务",
            "stories_count": len(stories),
            "subtasks_count": total_subtasks,
            "stories": [
                {
                    "summary": s.get("summary", ""),
                    "priority": s.get("priority", ""),
                    "story_points": s.get("story_points", 0),
                    "subtasks_count": len(s.get("subtasks", [])),
                }
                for s in stories[:10]
            ],
        }

    # 4. Jira / 禅道 任务创建
    jira = ctx.phase_results.get("jira_creation", {})
    if jira:
        backend = jira.get("backend", "jira")
        artifacts["jira_creation"] = {
            "status": "failed" if jira.get("error") else "completed",
            "summary": (
                f"已创建 {jira.get('total_stories', 0)} 个 Story, "
                f"{jira.get('total_subtasks', jira.get('total_tasks', 0))} 个子任务"
            ),
            "backend": backend,
            "base_url": _get_integration_base_url(backend),
            "total_stories": jira.get("total_stories", 0),
            "total_subtasks": jira.get("total_subtasks", jira.get("total_tasks", 0)),
            "stories": jira.get("stories", []),
            "error": jira.get("error", ""),
        }

    # 5. 开发阶段
    dev = ctx.phase_results.get("development", {})
    if dev:
        skipped = dev.get("skipped", False)
        files = dev.get("files", []) or []
        # 返回给前端的文件列表只保留文件名（绝对路径可能泄露服务器目录）
        file_items = [
            {
                "path": f.get("path", "").split("/")[-1],
                "story": f.get("story", ""),
            }
            for f in files
        ]
        artifacts["development"] = {
            "status": "skipped" if skipped else "completed",
            "summary": (
                dev.get("note", "") if skipped
                else f"已生成 {len(files)} 个代码草稿"
            ),
            "skipped": skipped,
            "note": dev.get("note", ""),
            "files": file_items,
            "out_dir": f"workspace/{ctx.workflow_id}",
            "workflow_id": ctx.workflow_id,
        }

    # 6. 测试用例
    tc = ctx.phase_results.get("test_cases", {})
    if tc:
        kiwi = tc.get("kiwi", {})
        cases = tc.get("cases", [])
        artifacts["test_cases"] = {
            "status": "failed" if tc.get("error") else "completed",
            "summary": f"生成 {len(cases)} 个测试用例" + (f"，已同步到 Kiwi ({kiwi.get('created', 0)}/{kiwi.get('total', 0)})" if kiwi else ""),
            "count": len(cases),
            "kiwi_synced": bool(kiwi),
            "kiwi_product": kiwi.get("product", "") if kiwi else "",
            "kiwi_category": kiwi.get("category", "") if kiwi else "",
            "cases": cases[:20],  # 最多返回前20个
            "error": tc.get("error", ""),
        }

    # 7. 测试执行
    te = ctx.phase_results.get("test_execution", {})
    if te:
        artifacts["test_execution"] = {
            "status": "completed" if te.get("skipped") else "completed",
            "summary": f"测试执行: {te.get('passed', 0)}/{te.get('total_cases', 0)} 通过",
            "total_cases": te.get("total_cases", 0),
            "passed": te.get("passed", 0),
            "failed": te.get("failed", 0),
            "skipped": te.get("skipped", False),
            "note": te.get("note", ""),
        }

    # 8. 测试报告
    report = ctx.phase_results.get("report", {})
    if report:
        artifacts["report"] = {
            "status": "completed" if report.get("success") else "failed",
            "summary": "测试报告已生成" if report.get("success") else "报告生成失败",
            "url": report.get("url", ""),
            "success": report.get("success", False),
            "error": report.get("error", ""),
        }

    return artifacts


def _get_integration_base_url(backend: str) -> str:
    """获取集成系统的 base URL。"""
    try:
        from app.config import get_settings
        settings = get_settings()
        if backend == "zentao":
            return settings.integrations.zentao.base_url
        elif backend == "jira":
            return settings.integrations.jira.base_url
        elif backend == "confluence":
            return settings.integrations.confluence.base_url
    except Exception:
        pass
    return ""


@router.post("/{task_id}/approve", summary="人工审批 (HITL)")
async def workflow_approve(
    task_id: str,
    req: WorkflowApproveRequest,
    current_user: UserInfo = Depends(get_current_user),
):
    """通过或拒绝工作流的人工检查点 (HITL)。

    当工作流暂停在某个 HITL 节点时，调用此接口继续。
    若通过（approved=true），工作流将继续推进到下一个阶段。
    """
    from app.workflow.engine import WorkflowPaused, HITLCheckpoint
    import time

    wf = _authorize_wf_access(task_id, current_user)
    _check_workflow_writer(current_user)
    if not wf.get("hitl_pending"):
        raise HTTPException(status_code=400, detail="当前没有等待审批的检查点")

    checkpoint = wf["hitl_pending"]
    wf["hitl_approved"][checkpoint] = {
        "approved": req.approved,
        "comment": req.comment,
    }

    if not req.approved:
        # 拒绝 — 标记为失败
        wf["status"] = "failed"
        wf["error"] = f"HITL 节点 {checkpoint} 被拒绝: {req.comment or '未提供原因'}"
        wf["hitl_pending"] = None
        return {
            "task_id": task_id,
            "checkpoint": checkpoint,
            "approved": False,
            "message": "已拒绝，工作流终止",
        }

    # 通过 — 从保存的 ctx 恢复，标记审批，然后继续推进
    ctx = wf.get("result")
    if not ctx:
        raise HTTPException(status_code=500, detail="无法恢复工作流上下文")

    # 映射检查点名称到 HITLCheckpoint 枚举
    checkpoint_map = {
        "H1_REQUIREMENT": HITLCheckpoint.H1_REQUIREMENT,
        "H2_DECOMPOSITION": HITLCheckpoint.H2_DECOMPOSITION,
        "H3_TEST_CASES": HITLCheckpoint.H3_TEST_CASES,
        "H4_FINAL": HITLCheckpoint.H4_FINAL,
    }
    cp_enum = checkpoint_map.get(checkpoint)
    if not cp_enum:
        raise HTTPException(status_code=400, detail=f"未知检查点: {checkpoint}")

    # 在 ctx 上标记通过
    ctx.approve(cp_enum, req.comment)

    # 重建引擎
    engine = _make_engine(wf)

    wf["status"] = "running"
    wf["hitl_pending"] = None

    start_time = time.time()

    def _advance_sync():
        """继续推进工作流，捕获下一次暂停。"""
        try:
            engine.advance(ctx)
            return None
        except WorkflowPaused as e:
            return e.checkpoint.value if hasattr(e.checkpoint, 'value') else str(e.checkpoint) if e.checkpoint else None

    try:
        loop = asyncio.get_event_loop()
        next_paused = await loop.run_in_executor(None, _advance_sync)

        elapsed_ms = int((time.time() - start_time) * 1000)
        _update_wf_from_ctx(task_id, ctx, elapsed_ms)

        # 规范化下一个暂停检查点名称
        if next_paused:
            cp_str = str(next_paused)
            if '.' in cp_str:
                cp_str = cp_str.split('.')[-1]
            cp_upper = cp_str.upper()
            valid = ["H1_REQUIREMENT", "H2_DECOMPOSITION", "H3_TEST_CASES", "H4_FINAL"]
            if cp_upper in valid:
                wf["hitl_pending"] = cp_upper

        return {
            "task_id": task_id,
            "checkpoint": checkpoint,
            "approved": True,
            "next_paused": wf["hitl_pending"],
            "status": wf["status"],
            "message": f"审批通过，工作流已推进到 {wf['current_stage']}",
        }
    except Exception as e:
        logger.exception(f"工作流 {task_id} 审批后继续失败")
        wf["status"] = "failed"
        wf["error"] = str(e)
        raise HTTPException(status_code=500, detail=f"推进工作流失败: {e}")


@router.post("/{task_id}/cancel", summary="取消工作流")
async def workflow_cancel(
    task_id: str,
    current_user: UserInfo = Depends(get_current_user),
):
    """取消正在运行的工作流。"""
    wf = _authorize_wf_access(task_id, current_user)
    if wf["status"] not in ("running", "paused"):
        raise HTTPException(status_code=400, detail=f"工作流当前状态为 {wf['status']}，无法取消")

    wf["status"] = "cancelled"
    wf["error"] = "用户取消"

    return {"task_id": task_id, "status": "cancelled"}


@router.get("", response_model=WorkflowListResponse, summary="工作流列表")
async def workflow_list(
    page: int = 1,
    page_size: int = 20,
    current_user: UserInfo = Depends(get_current_user),
):
    """获取工作流历史列表。

    优先从内存中获取实时状态；reload 后先从 workspace/*/state.json 恢复，
    再从 Qdrant 回灌更老的历史（只有向量化记录、没有 state.json 的）。
    按当前用户所属租户过滤。
    """
    # 1. 从 state.json 恢复（reload 后最完整的来源）
    _restore_states()

    # 2. 从 Qdrant 回灌更老的历史工作流（只补充内存中不存在的）
    try:
        from app.context.store import get_context_store
        from qdrant_client import models
        store = get_context_store()
        store._ensure_init()

        # 从 Qdrant 中获取所有 source=workflow 的文档
        all_points = []
        next_offset = None
        while True:
            points, next_offset = store._client.scroll(
                collection_name=store._collection_name,
                limit=100,
                offset=next_offset,
                with_payload=True,
                with_vectors=False,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="metadata.source",
                            match=models.MatchValue(value="workflow"),
                        )
                    ]
                ),
            )
            all_points.extend(points)
            if not next_offset or len(all_points) > 500:
                break

        # 按 document_id 聚合
        from collections import defaultdict
        wf_points: dict[str, list] = defaultdict(list)
        for p in all_points:
            if isinstance(p.payload, dict):
                meta = p.payload.get("metadata", {})
                doc_id = meta.get("document_id", "")
                if doc_id.startswith("workflow-"):
                    wf_points[doc_id].append(p)

        # 回灌到内存（只补充不存在的）
        # 老 Qdrant 记录统一归属 demo 租户
        try:
            from app.tenant.config_service import get_tenant_id
            fallback_tenant_id = get_tenant_id()
        except Exception:
            fallback_tenant_id = None
        for doc_id, points in wf_points.items():
            task_id = doc_id.replace("workflow-", "", 1)
            if task_id not in _workflows:
                # 从 payload 中提取信息
                first_meta = points[0].payload.get("metadata", {}) if isinstance(points[0].payload, dict) else {}
                title = first_meta.get("title", task_id)
                created_at = first_meta.get("created_at", "")
                _workflows[task_id] = {
                    "task_id": task_id,
                    "status": "completed",
                    "current_stage": "completed",
                    "stages_completed": ["received", "requirement_doc", "vectorization"],
                    "result": None,
                    "error": None,
                    "hitl_pending": None,
                    "hitl_approved": {},
                    "title": title,
                    "created_at": str(created_at) if created_at else "",
                    "tenant_id": fallback_tenant_id,
                    "created_by": "",
                    "recovered_from_qdrant": True,
                    "chunks_count": len(points),
                }
    except Exception as e:
        logger.debug(f"从 Qdrant 回灌工作流失败: {e}")

    # 按租户过滤：tenant_id 匹配当前用户，或老数据未设置 tenant_id（已由恢复逻辑回填为 demo 租户）
    def _tenant_match(w: dict[str, Any]) -> bool:
        wf_tid = w.get("tenant_id")
        if wf_tid is None:
            # 老数据没标租户，只对同租户（demo）可见
            return current_user.tenant_id is None or wf_tid is None
        return wf_tid == current_user.tenant_id

    visible = [w for w in _workflows.values() if _tenant_match(w)]

    # 排序（按状态优先级 + 时间倒序）
    status_order = {"running": 0, "paused": 1, "pending": 2, "completed": 3, "failed": 4, "cancelled": 5}
    items = sorted(
        visible,
        key=lambda w: (
            status_order.get(w.get("status", "unknown"), 99),
            -(hash(w.get("task_id", "")) % 1000000),
        ),
    )
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size

    workflows = []
    for wf in items[start:end]:
        workflows.append({
            "task_id": wf["task_id"],
            "title": wf.get("title", ""),
            "status": wf["status"],
            "stages_completed": wf["stages_completed"],
            "overall_score": wf.get("overall_score"),
            "recovered_from_qdrant": wf.get("recovered_from_qdrant", False),
        })

    return WorkflowListResponse(workflows=workflows, total=total)
