"""Audit Logger —— 审计日志。

记录：
- 所有工具调用
- 安全事件
- 审批记录
- 关键操作

支持：文件存储 + 数据库存储
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from app.logging_config import get_logger

logger = get_logger(__name__)


class AuditLogger:
    """审计日志记录器。"""

    def __init__(
        self,
        log_dir: str = "./data/audit_logs",
        *,
        enabled: bool = True,
    ) -> None:
        self.log_dir = Path(log_dir)
        self.enabled = enabled
        if enabled:
            self.log_dir.mkdir(parents=True, exist_ok=True)

    # ---- 工具调用审计 ----

    def log_tool_call(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        user_id: str = "",
        session_id: str = "",
        trace_id: str = "",
    ) -> None:
        """记录工具调用。"""
        if not self.enabled:
            return
        # 脱敏输入：移除敏感字段
        safe_input = self._sanitize(tool_input)
        self._write_audit_entry(
            event_type="tool_call",
            severity="info",
            data={
                "tool_name": tool_name,
                "input": safe_input,
                "user_id": user_id,
                "session_id": session_id,
                "trace_id": trace_id,
            },
        )

    def log_tool_result(
        self,
        tool_name: str,
        success: bool,
        error: str = "",
        execution_time_ms: float = 0.0,
        trace_id: str = "",
    ) -> None:
        """记录工具执行结果。"""
        if not self.enabled:
            return
        self._write_audit_entry(
            event_type="tool_result",
            severity="info" if success else "warning",
            data={
                "tool_name": tool_name,
                "success": success,
                "error": error,
                "execution_time_ms": execution_time_ms,
                "trace_id": trace_id,
            },
        )

    # ---- 安全事件 ----

    def log_security_event(
        self,
        event_type: str,
        severity: str = "medium",
        description: str = "",
        source: str = "",
        user_id: str = "",
        session_id: str = "",
        trace_id: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """记录安全事件。"""
        if not self.enabled:
            return
        self._write_audit_entry(
            event_type=event_type,
            severity=severity,
            data={
                "description": description,
                "source": source,
                "user_id": user_id,
                "session_id": session_id,
                "trace_id": trace_id,
                "details": details or {},
            },
        )

    # ---- 审批记录 ----

    def log_approval(
        self,
        request_type: str,
        status: str,
        requester: str = "",
        approver: str = "",
        resource: str = "",
        reason: str = "",
    ) -> None:
        """记录审批操作。"""
        if not self.enabled:
            return
        self._write_audit_entry(
            event_type="approval",
            severity="info",
            data={
                "request_type": request_type,
                "status": status,
                "requester": requester,
                "approver": approver,
                "resource": resource,
                "reason": reason,
            },
        )

    # ---- 内部方法 ----

    def _write_audit_entry(self, event_type: str, severity: str, data: dict[str, Any]) -> None:
        """写入审计日志。"""
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "event_type": event_type,
            "severity": severity,
            **data,
        }
        try:
            # 按天分割文件
            day_file = self.log_dir / f"audit_{datetime.utcnow().strftime('%Y%m%d')}.log"
            with open(day_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.warning(f"写入审计日志失败: {e}")

    @staticmethod
    def _sanitize(data: dict[str, Any]) -> dict[str, Any]:
        """脱敏敏感字段。"""
        sensitive_keys = {
            "password", "passwd", "token", "api_key", "apikey",
            "secret", "private_key", "authorization",
        }
        result = {}
        for key, value in data.items():
            if key.lower() in sensitive_keys:
                result[key] = "***REDACTED***"
            elif isinstance(value, dict):
                result[key] = AuditLogger._sanitize(value)
            else:
                result[key] = value
        return result
