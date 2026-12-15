"""Security Event Bus —— 安全事件总线。

全局安全事件的发布/订阅机制。
各模块可以发布安全事件，订阅者可以接收并处理。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from app.models.base import PlatformBaseModel


class SecurityEvent(PlatformBaseModel):
    """安全事件。"""
    event_id: str = ""
    event_type: str = ""
    severity: str = "medium"  # low / medium / high / critical
    description: str = ""
    source: str = ""

    user_id: str = ""
    session_id: str = ""
    trace_id: str = ""

    details: dict[str, Any] = {}
    timestamp: str = ""


class SecurityEventBus:
    """安全事件总线。

    发布订阅模式，支持全局安全事件分发。
    """

    def __init__(self) -> None:
        self._subscribers: list[Callable[[SecurityEvent], None]] = []
        self._events: list[SecurityEvent] = []
        self._max_history = 1000

    def subscribe(self, callback: Callable[[SecurityEvent], None]) -> None:
        """订阅安全事件。"""
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[SecurityEvent], None]) -> None:
        """取消订阅。"""
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def publish(
        self,
        event_type: str,
        *,
        severity: str = "medium",
        description: str = "",
        source: str = "",
        user_id: str = "",
        session_id: str = "",
        trace_id: str = "",
        details: dict[str, Any] | None = None,
    ) -> SecurityEvent:
        """发布安全事件。"""
        import uuid
        event = SecurityEvent(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            severity=severity,
            description=description,
            source=source,
            user_id=user_id,
            session_id=session_id,
            trace_id=trace_id,
            details=details or {},
            timestamp=datetime.utcnow().isoformat() + "Z",
        )

        # 保存历史
        self._events.append(event)
        if len(self._events) > self._max_history:
            self._events = self._events[-self._max_history:]

        # 通知订阅者
        for callback in self._subscribers:
            try:
                callback(event)
            except Exception:
                pass  # 订阅者异常不影响其他

        return event

    def get_events(
        self,
        *,
        event_type: str | None = None,
        severity: str | None = None,
        limit: int = 100,
    ) -> list[SecurityEvent]:
        """获取历史事件。"""
        events = list(reversed(self._events))
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        if severity:
            events = [e for e in events if e.severity == severity]
        return events[:limit]

    def get_summary(self) -> dict[str, Any]:
        """获取事件统计摘要。"""
        total = len(self._events)
        by_type: dict[str, int] = {}
        by_severity: dict[str, int] = {}

        for event in self._events:
            by_type[event.event_type] = by_type.get(event.event_type, 0) + 1
            by_severity[event.severity] = by_severity.get(event.severity, 0) + 1

        return {
            "total": total,
            "by_type": by_type,
            "by_severity": by_severity,
        }

    def clear(self) -> None:
        """清空历史事件（测试用）。"""
        self._events.clear()


# 全局单例
_instance: SecurityEventBus | None = None


def get_event_bus() -> SecurityEventBus:
    """获取全局安全事件总线。"""
    global _instance
    if _instance is None:
        _instance = SecurityEventBus()
    return _instance
