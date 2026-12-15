"""工具平面路由。

提供工具注册列表、工具执行、权限查询等 API。
工具执行经过 6 层管道：输入验证 → 授权 → 策略检查 → 审计日志 → 执行 → 输出验证。
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException

from app.interfaces.api.routes.auth import get_current_user
from app.logging_config import get_logger
from ..schemas import ToolExecuteRequest, ToolExecuteResponse, ToolInfo

logger = get_logger(__name__)
router = APIRouter()


def _get_registry():
    """获取工具注册表（懒加载）。"""
    from app.tools.registry import get_tool_registry
    return get_tool_registry()


@router.get("", summary="工具列表")
async def list_tools(category: str | None = None, permission: str | None = None):
    """获取所有已注册工具的列表。

    - 可按分类或权限级别过滤
    - 每个工具包含：名称、描述、权限、输入/输出 Schema
    """
    registry = _get_registry()
    tools = registry.list()

    result = []
    for t in tools:
        if category and t.get("category") != category:
            continue
        if permission and t.get("permission") != permission:
            continue
        result.append(ToolInfo(
            name=t.get("name", ""),
            description=t.get("description", ""),
            permission=t.get("permission", "READ"),
            category=t.get("category", "general"),
            input_schema=t.get("input_schema", {}),
            output_schema=t.get("output_schema", {}),
        ))

    return {"tools": result, "total": len(result)}


@router.get("/categories", summary="工具分类")
async def tool_categories():
    """获取工具分类统计。"""
    registry = _get_registry()
    tools = registry.list()

    categories: dict[str, int] = {}
    permissions: dict[str, int] = {}

    for t in tools:
        cat = t.get("category", "general")
        perm = t.get("permission", "READ")
        categories[cat] = categories.get(cat, 0) + 1
        permissions[perm] = permissions.get(perm, 0) + 1

    return {
        "categories": categories,
        "permissions": permissions,
        "total": len(tools),
    }


@router.get("/{tool_name}", response_model=ToolInfo, summary="工具详情")
async def get_tool(tool_name: str):
    """获取指定工具的详细信息，包括输入输出 Schema。"""
    registry = _get_registry()
    try:
        tool = registry.get(tool_name)
    except Exception:
        raise HTTPException(status_code=404, detail=f"工具 {tool_name} 不存在")

    return ToolInfo(
        name=tool.name,
        description=tool.description,
        permission=tool.permission.value if hasattr(tool.permission, "value") else str(tool.permission),
        category=getattr(tool, "category", "general"),
        input_schema=getattr(tool, "input_schema", {}),
        output_schema=getattr(tool, "output_schema", {}),
    )


@router.post("/execute", response_model=ToolExecuteResponse, summary="执行工具")
async def execute_tool(
    req: ToolExecuteRequest,
    current_user=Depends(get_current_user),
):
    """执行指定工具。

    执行会经过完整的 6 层工具管道：
    1. Input Validation —— 输入参数 Pydantic 验证
    2. Authorization —— 用户权限检查
    3. Policy Check —— 策略引擎检查
    4. Audit Log —— 审计日志记录
    5. Execution —— 工具实际执行
    6. Output Validation —— 输出结果验证

    **注意**：HIGH_RISK 和 SYSTEM 级别的工具需要额外审批。
    """
    registry = _get_registry()
    start_time = time.time()

    try:
        from app.tools.base import ToolContext

        ctx = ToolContext(
            user_id=current_user.username,
            user_roles=[current_user.role] if current_user.role else [],
            session_id=req.session_id or "api-session",
            tenant_id=current_user.tenant_id,
            trace_id="",
        )

        result = registry.execute(
            tool_name=req.tool_name,
            tool_input=req.parameters,
            context=ctx,
        )

        execution_time = (time.time() - start_time) * 1000

        return ToolExecuteResponse(
            tool_name=req.tool_name,
            success=result.success if hasattr(result, "success") else True,
            result=result.data if hasattr(result, "data") else result,
            execution_time_ms=execution_time,
            error=None,
        )

    except Exception as e:
        execution_time = (time.time() - start_time) * 1000
        logger.error(f"工具执行失败: {req.tool_name} - {e}")
        return ToolExecuteResponse(
            tool_name=req.tool_name,
            success=False,
            result=None,
            execution_time_ms=execution_time,
            error=str(e),
        )


@router.post("/{tool_name}/test", summary="测试工具连通性")
async def test_tool(tool_name: str):
    """测试工具是否可以正常连通/初始化。"""
    registry = _get_registry()
    try:
        tool = registry.get(tool_name)
        test_func = getattr(tool, "test_connection", None)
        if test_func:
            ok = test_func()
            return {"tool": tool_name, "testable": True, "connected": ok}
        return {"tool": tool_name, "testable": False, "message": "该工具不支持连通性测试"}
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"工具 {tool_name} 不存在: {e}")


@router.get("/pipeline/status", summary="6 层管道与 Hooks 状态")
async def pipeline_status():
    """返回工具执行 6 层管道的当前状态与已注册 hooks，供 UI「6 层管道设置」展示。"""
    from app.observability.hooks import get_hooks
    hooks = get_hooks()
    layers = [
        {"n": 1, "name": "输入验证", "impl": "Pydantic 模型校验", "enabled": True},
        {"n": 2, "name": "授权检查", "impl": "RBAC（READ 放行 / WRITE+ 交策略引擎）", "enabled": True},
        {"n": 3, "name": "策略检查", "impl": "PolicyEngine + per-tool 动态 HITL", "enabled": True},
        {"n": 4, "name": "审计日志", "impl": "audit_logger.log_tool_call", "enabled": True},
        {"n": 4.5, "name": "Pre/Post Hooks", "impl": "HookRegistry（预算拦截 / 脱敏）", "enabled": True},
        {"n": 5, "name": "执行", "impl": "tool.run() / tool.arun()", "enabled": True},
        {"n": 6, "name": "输出验证", "impl": "输出 Pydantic 模型校验", "enabled": True},
    ]
    return {
        "layers": layers,
        "pre_hooks": list(hooks._pre_hooks.keys()),
        "post_hooks": list(hooks._post_hooks.keys()),
        "tool_count": len(_get_registry().list_tools()),
    }
