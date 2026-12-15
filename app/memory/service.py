"""MemoryService —— 调用者记忆的存取与召回。

设计借鉴 Hermes 的 MEMORY.md / USER.md 模式，但用 Yunxuan 自己的基础设施：
- 存储：SQLModel 表（结构化）+ 可选 embedding（语义召回）
- 召回：会话启动时按 user_id 取 top-K，拼成一段注入 system_prompt
- 写入：Agent 通过 memory_add 工具自行积累，不依赖人工维护
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, select

from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import UserMemory

logger = get_logger(__name__)

# 记忆快照上限（借鉴 Hermes 的 token 预算理念）
MAX_MEMORY_SNIPPETS = 8
MAX_MEMORY_CHARS = 1500


class MemoryService:
    """记忆存取服务。"""

    def add(
        self,
        user_id: str,
        content: str,
        *,
        kind: str = "preference",
        importance: int = 1,
        tenant_id: int | None = None,
    ) -> UserMemory:
        """添加一条记忆。"""
        mem = UserMemory(
            user_id=user_id,
            content=content,
            kind=kind,
            importance=max(1, min(5, importance)),
            tenant_id=tenant_id,
        )
        with Session(get_engine()) as session:
            session.add(mem)
            session.commit()
            session.refresh(mem)
        logger.debug(f"[Memory] 为 user={user_id} 添加记忆: {content[:50]}")
        return mem

    def remove(self, memory_id: int, user_id: str) -> bool:
        """删除一条记忆（仅本人）。"""
        with Session(get_engine()) as session:
            mem = session.get(UserMemory, memory_id)
            if mem is None or mem.user_id != user_id:
                return False
            session.delete(mem)
            session.commit()
            return True

    def search(self, user_id: str, keyword: str = "", limit: int = 20) -> list[UserMemory]:
        """按关键词检索该用户记忆（简单子串匹配；有 embedding 时可升级为语义召回）。"""
        with Session(get_engine()) as session:
            stmt = select(UserMemory).where(UserMemory.user_id == user_id)
            rows = session.exec(stmt).all()
            if keyword:
                kw = keyword.lower()
                rows = [r for r in rows if kw in r.content.lower()]
            # 按重要性排序，取最近 N 条
            rows.sort(key=lambda r: (r.importance, r.created_at), reverse=True)
            return rows[:limit]

    def build_system_prompt_snippet(self, user_id: str) -> str:
        """构建注入 system_prompt 的记忆快照片段。

        借鉴 Hermes：会话启动时把该用户的关键记忆作为冻结快照注入。
        """
        rows = self.search(user_id, limit=MAX_MEMORY_SNIPPETS)
        if not rows:
            return ""

        lines = ["# 已知关于该用户 / 项目的记忆"]
        total = 0
        for r in rows:
            entry = f"- [{r.kind}] {r.content}"
            if total + len(entry) > MAX_MEMORY_CHARS:
                break
            lines.append(entry)
            total += len(entry)
        return "\n".join(lines)


# 全局单例
_instance: MemoryService | None = None


def get_memory_service() -> MemoryService:
    global _instance
    if _instance is None:
        _instance = MemoryService()
    return _instance
