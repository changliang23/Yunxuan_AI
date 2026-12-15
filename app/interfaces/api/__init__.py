"""FastAPI API Server —— 接入层 REST API。

提供工作流、Agent、工具、评估、集成、可观测性等模块的 REST 接口。
"""

from .main import app, create_app

__all__ = ["app", "create_app"]
