"""FastAPI 应用主入口。"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.logging_config import get_logger, setup_logging

from .routes import (
    auth_router,
    workflow_router,
    tools_router,
    agents_router,
    evaluation_router,
    integrations_router,
    observability_router,
    system_router,
    context_router,
    security_router,
    sandbox_router,
    websocket_router,
    test_management_router,
)
from .routes.tenant import router as tenant_router
from .routes.admin import router as admin_router

logger = get_logger(__name__)


async def _bootstrap() -> None:
    """启动时初始化：建表、demo 租户、admin 用户、记忆工具、默认 hooks。"""
    try:
        from app.state.database import init_db
        init_db()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] init_db 失败: {e}")

    try:
        from app.tenant.config_service import ensure_demo_tenant
        ensure_demo_tenant()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] ensure_demo_tenant 失败: {e}")

    try:
        from app.interfaces.api.routes.auth import seed_admin_user
        seed_admin_user()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] seed_admin_user 失败: {e}")

    try:
        from app.memory.tools import register_memory_tools
        register_memory_tools()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] register_memory_tools 失败: {e}")

    try:
        from app.test_management.manager import register_tools as register_tm_tools
        register_tm_tools()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] register_test_management_tools 失败: {e}")

    # 接线 6 层管道的 L3 策略引擎 + L4 审计日志
    try:
        from app.tools.registry import get_tool_registry
        from app.security.policy import PolicyEngine
        from app.security.audit import AuditLogger
        registry = get_tool_registry()
        registry.configure_pipeline(
            policy_engine=PolicyEngine.permissive(),
            audit_logger=AuditLogger(),
        )
        logger.info("[bootstrap] 工具管道 L3/L4 已接线 (policy_engine + audit_logger)")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] configure_pipeline 失败: {e}")

    # 触发 hooks 单例（注册预算/脱敏默认钩子）
    try:
        from app.observability.hooks import get_hooks
        get_hooks()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[bootstrap] hooks 初始化失败: {e}")


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。"""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """应用生命周期管理。"""
        setup_logging("INFO")
        await _bootstrap()
        yield

    app = FastAPI(
        title="云萱 AI 原生工程平台 API",
        description=(
            "Yunxuan AI Engineering Platform REST API\n\n"
            "提供 7 层架构的完整 API 接入：\n"
            "- 工作流管理 (Workflow)\n"
            "- Agent 协作 (Multi-Agent)\n"
            "- 工具平面 (Tool Plane)\n"
            "- 质量评估 (Evaluation)\n"
            "- 外部集成 (Integrations)\n"
            "- 可观测性 (Observability)\n"
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS 中间件 — 收紧来源，不再对全网开放
    # 本地开发：vite dev (5173)、直接访问后端 (8000)
    # 生产：由 ECS 上的 BFF/nginx 反代转发，浏览器侧不直接跨域调用；
    #       如有其他前端域（博客、演示站），在这里追加。
    allowed_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:4321",  # astro dev
        "http://127.0.0.1:4321",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册路由
    app.include_router(auth_router, prefix="/api/v1/auth", tags=["认证"])
    app.include_router(tenant_router, prefix="/api/v1/tenants", tags=["租户管理"])
    app.include_router(admin_router, prefix="/api/v1/admin", tags=["Admin"])
    app.include_router(system_router, prefix="/api/v1/system", tags=["系统"])
    app.include_router(workflow_router, prefix="/api/v1/workflow", tags=["工作流"])
    app.include_router(agents_router, prefix="/api/v1/agents", tags=["Agent 协作"])
    app.include_router(tools_router, prefix="/api/v1/tools", tags=["工具平面"])
    app.include_router(evaluation_router, prefix="/api/v1/evaluation", tags=["质量评估"])
    app.include_router(context_router, prefix="/api/v1/context", tags=["上下文/RAG"])
    app.include_router(security_router, prefix="/api/v1/security", tags=["安全层"])
    app.include_router(sandbox_router, prefix="/api/v1/sandbox", tags=["沙箱"])
    app.include_router(integrations_router, prefix="/api/v1/integrations", tags=["外部集成"])
    app.include_router(observability_router, prefix="/api/v1/observability", tags=["可观测性"])
    app.include_router(test_management_router, prefix="/api/v1/test-management", tags=["测试管理"])

    # WebSocket 路由（不带前缀，直接挂在根路径）
    app.include_router(websocket_router)

    return app


# 全局应用实例（供 uvicorn 直接启动）
app = create_app()
