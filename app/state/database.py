"""数据库引擎与会话管理。"""

from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlmodel import Session, SQLModel, create_engine

from app.config import DatabaseConfig, get_settings

_engine = None


def _build_engine(config: DatabaseConfig | None = None):
    config = config or get_settings().database
    url = config.url

    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        # 确保数据目录存在
        if "///" in url:
            db_path = url.split("///", 1)[1]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    return create_engine(
        url,
        echo=config.echo,
        connect_args=connect_args,
    )


def get_engine(config: DatabaseConfig | None = None):
    """获取数据库引擎（单例）。"""
    global _engine
    if _engine is None:
        _engine = _build_engine(config)
    return _engine


def init_db(config: DatabaseConfig | None = None) -> None:
    """初始化数据库，创建所有表。"""
    engine = get_engine(config)
    # 导入所有模型，确保 SQLModel.metadata 包含所有表
    from . import models  # noqa: F401
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """获取数据库会话（上下文管理器用）。"""
    engine = get_engine()
    with Session(engine) as session:
        yield session
