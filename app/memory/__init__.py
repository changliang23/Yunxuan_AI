"""记忆系统（Hermes 方案 C 原生复刻）。

- UserMemory 表：preference / fact / lesson
- 会话启动时召回 top-K 记忆，注入 system_prompt
- memory_add / memory_search / memory_remove 工具，供 Agent 自行读写
"""

from .service import MemoryService, get_memory_service

__all__ = ["MemoryService", "get_memory_service"]
