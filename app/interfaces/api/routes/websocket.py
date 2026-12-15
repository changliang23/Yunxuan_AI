"""WebSocket 实时推送路由。

提供工作流进度、Agent 消息、日志等实时数据推送。
"""

from __future__ import annotations

import asyncio
import json
from typing import Dict, Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.logging_config import get_logger

logger = get_logger(__name__)
router = APIRouter()


class ConnectionManager:
    """WebSocket 连接管理器。"""

    def __init__(self):
        # 全局连接
        self.active_connections: Set[WebSocket] = set()
        # 按工作流 ID 分组
        self.workflow_connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, workflow_id: str | None = None):
        await websocket.accept()
        self.active_connections.add(websocket)
        if workflow_id:
            if workflow_id not in self.workflow_connections:
                self.workflow_connections[workflow_id] = set()
            self.workflow_connections[workflow_id].add(websocket)

    def disconnect(self, websocket: WebSocket, workflow_id: str | None = None):
        self.active_connections.discard(websocket)
        if workflow_id and workflow_id in self.workflow_connections:
            self.workflow_connections[workflow_id].discard(websocket)

    async def broadcast(self, message: dict):
        """向所有连接广播消息。"""
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.active_connections.discard(connection)

    async def send_to_workflow(self, workflow_id: str, message: dict):
        """向指定工作流的所有连接发送消息。"""
        connections = self.workflow_connections.get(workflow_id, set())
        for connection in list(connections):
            try:
                await connection.send_json(message)
            except Exception:
                connections.discard(connection)


manager = ConnectionManager()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """全局 WebSocket 端点，接收所有实时推送。

    消息类型：
    - `workflow.progress` — 工作流进度更新
    - `workflow.log` — 工作流日志
    - `agent.message` — Agent 消息
    - `tool.completed` — 工具执行完成
    - `security.alert` — 安全告警
    - `metric.update` — 指标更新
    """
    await manager.connect(websocket)

    # 发送连接成功消息
    await websocket.send_json({
        "type": "system.connected",
        "data": {"message": "WebSocket 连接已建立"},
    })

    try:
        while True:
            # 接收客户端消息（心跳、订阅等）
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                msg_type = msg.get("type", "")

                if msg_type == "ping":
                    await websocket.send_json({"type": "pong", "data": {"ts": msg.get("ts")}})
                elif msg_type == "subscribe":
                    # 订阅特定工作流
                    wf_id = msg.get("workflow_id")
                    if wf_id:
                        if wf_id not in manager.workflow_connections:
                            manager.workflow_connections[wf_id] = set()
                        manager.workflow_connections[wf_id].add(websocket)
                        await websocket.send_json({
                            "type": "system.subscribed",
                            "data": {"workflow_id": wf_id},
                        })
                elif msg_type == "unsubscribe":
                    wf_id = msg.get("workflow_id")
                    if wf_id and wf_id in manager.workflow_connections:
                        manager.workflow_connections[wf_id].discard(websocket)
                        await websocket.send_json({
                            "type": "system.unsubscribed",
                            "data": {"workflow_id": wf_id},
                        })

            except json.JSONDecodeError:
                pass

    except WebSocketDisconnect:
        manager.disconnect(websocket)
        logger.info("WebSocket 连接断开")
    except Exception as e:
        logger.warning(f"WebSocket 错误: {e}")
        manager.disconnect(websocket)


@router.websocket("/ws/llm/stream")
async def llm_stream_websocket(websocket: WebSocket):
    """LLM 流式输出端点。

    客户端发送: {"type": "start", "prompt": "...", "system": "...", "tenant_id": 1}
    服务端逐 token 推送: {"type": "token", "data": {"text": "..."}}
    结束: {"type": "done", "data": {"usage": {...}}}
    """
    await manager.connect(websocket)
    await websocket.send_json({"type": "system.connected", "data": {"message": "LLM 流式通道已建立"}})

    try:
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
            except json.JSONDecodeError:
                continue

            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "data": {"ts": msg.get("ts")}})
                continue

            if msg.get("type") != "start":
                continue

            prompt = msg.get("prompt", "")
            system = msg.get("system", "")
            tenant_id = msg.get("tenant_id")

            try:
                from app.llm.client import get_llm_client
                from langchain_core.messages import HumanMessage, SystemMessage

                client = get_llm_client()
                messages = []
                if system:
                    messages.append(SystemMessage(content=system))
                messages.append(HumanMessage(content=prompt))

                # 超预算自动挂起
                if tenant_id is not None:
                    try:
                        from app.tenant.usage import QuotaExceededError, check_quota
                        check_quota(tenant_id)
                    except QuotaExceededError as e:
                        await websocket.send_json({"type": "error", "data": {"message": str(e), "suspended": True}})
                        continue

                async for chunk in client.stream(messages):
                    text = getattr(chunk, "content", "") or ""
                    if text:
                        await websocket.send_json({"type": "token", "data": {"text": text}})

                usage = {}
                meta = getattr(chunk, "usage_metadata", None) if "chunk" in dir() else None
                if meta:
                    usage = dict(meta)
                await websocket.send_json({"type": "done", "data": {"usage": usage}})

            except Exception as e:  # noqa: BLE001
                await websocket.send_json({"type": "error", "data": {"message": str(e)}})

    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"LLM stream WebSocket 错误: {e}")
        manager.disconnect(websocket)


@router.websocket("/ws/workflow/{workflow_id}")
async def workflow_websocket(websocket: WebSocket, workflow_id: str):
    """指定工作流的 WebSocket 端点。

    只接收该工作流的实时进度和日志。
    """
    await manager.connect(websocket, workflow_id=workflow_id)

    await websocket.send_json({
        "type": "system.connected",
        "data": {"workflow_id": workflow_id, "message": "工作流实时连接已建立"},
    })

    try:
        # 模拟实时推送（演示用）
        # 实际场景中由工作流引擎主动推送
        await asyncio.sleep(1)
        await websocket.send_json({
            "type": "workflow.progress",
            "data": {
                "workflow_id": workflow_id,
                "stage": "requirement_analysis",
                "progress": 10,
                "message": "正在进行需求分析...",
            },
        })

        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong", "data": {"ts": msg.get("ts")}})
            except json.JSONDecodeError:
                pass

    except WebSocketDisconnect:
        manager.disconnect(websocket, workflow_id=workflow_id)
    except Exception:
        manager.disconnect(websocket, workflow_id=workflow_id)


# ---- 供后端调用的推送函数 ----

async def push_workflow_progress(workflow_id: str, stage: str, progress: int, message: str = ""):
    """推送工作流进度更新。"""
    await manager.send_to_workflow(workflow_id, {
        "type": "workflow.progress",
        "data": {
            "workflow_id": workflow_id,
            "stage": stage,
            "progress": progress,
            "message": message,
        },
    })


async def push_workflow_log(workflow_id: str, level: str, message: str):
    """推送工作流日志。"""
    from datetime import datetime
    await manager.send_to_workflow(workflow_id, {
        "type": "workflow.log",
        "data": {
            "workflow_id": workflow_id,
            "level": level,
            "message": message,
            "timestamp": datetime.now().isoformat(),
        },
    })


async def push_agent_message(workflow_id: str, agent: str, message: str, role: str = "assistant"):
    """推送 Agent 消息。"""
    await manager.send_to_workflow(workflow_id, {
        "type": "agent.message",
        "data": {
            "workflow_id": workflow_id,
            "agent": agent,
            "role": role,
            "message": message,
        },
    })


async def push_security_alert(alert: dict):
    """推送安全告警（全局广播）。"""
    await manager.broadcast({
        "type": "security.alert",
        "data": alert,
    })
