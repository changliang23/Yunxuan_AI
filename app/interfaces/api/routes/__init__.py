"""API 路由模块汇总。"""

from .auth import router as auth_router
from .workflow import router as workflow_router
from .tools import router as tools_router
from .agents import router as agents_router
from .evaluation import router as evaluation_router
from .integrations import router as integrations_router
from .observability import router as observability_router
from .system import router as system_router
from .context import router as context_router
from .security import router as security_router
from .sandbox import router as sandbox_router
from .websocket import router as websocket_router
from .test_management import router as test_management_router

__all__ = [
    "auth_router",
    "workflow_router",
    "tools_router",
    "agents_router",
    "evaluation_router",
    "integrations_router",
    "observability_router",
    "system_router",
    "context_router",
    "security_router",
    "sandbox_router",
    "websocket_router",
    "test_management_router",
]
