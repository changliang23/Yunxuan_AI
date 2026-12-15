"""云萱 AI 原生工程平台 —— FastAPI 启动入口。

使用方式:
    # 开发模式
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

    # 生产模式
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
"""

from __future__ import annotations

from app.interfaces.api import app

__all__ = ["app"]
