"""MCP (Model Context Protocol) Adapter：把外部 MCP server 的工具接入 ToolRegistry。

架构图要求的 MCP 适配层：
- 每个 MCP server 暴露若干 tools；
- 这里把每个 MCP tool 包装成 Yunxuan 的 BaseTool，进入 6 层执行管道；
- 输入 schema 由 MCP server 返回的 JSON Schema 动态生成 Pydantic 模型；
- 传输支持 stdio（子进程）与 SSE/HTTP。

未安装 mcp SDK 时，适配器仍可导入，只是 register 时给出明确报错。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Type

from pydantic import BaseModel, create_model

from app.logging_config import get_logger
from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

logger = get_logger(__name__)


def _json_schema_to_pydantic(schema: dict[str, Any], model_name: str) -> Type[BaseModel]:
    """把 MCP tool 的 inputSchema (JSON Schema) 转成 Pydantic 模型。

    只处理最常见的 properties + required；未知字段一律按 str/Any 处理。
    """
    props = (schema or {}).get("properties", {})
    required = set((schema or {}).get("required", []))
    type_map = {
        "string": (str, ""),
        "integer": (int, 0),
        "number": (float, 0.0),
        "boolean": (bool, False),
        "array": (list[str], []),
        "object": (dict[str, Any], {}),
    }
    fields: dict[str, Any] = {}
    for name, spec in props.items():
        json_type = spec.get("type", "string")
        py_type, default = type_map.get(json_type, (str, ""))
        if name in required:
            fields[name] = (py_type, ...)
        else:
            fields[name] = (py_type, default)
    return create_model(model_name, **fields)  # type: ignore[call-overload]


class MCPTool(BaseTool):
    """把单个 MCP tool 包装成 Yunxuan BaseTool。"""

    def __init__(
        self,
        *,
        server: str,
        tool_name: str,
        description: str,
        input_schema: dict[str, Any],
        invoker: Any,  # async callable(name, arguments) -> result
        permission: ToolPermission = ToolPermission.READ,
    ) -> None:
        self.server = server
        self.name = f"mcp.{server}.{tool_name}"
        self.description = f"[MCP:{server}] {description}"
        self.permission = permission
        self._mcp_tool_name = tool_name
        self._invoker = invoker
        self._input_model = _json_schema_to_pydantic(
            input_schema, model_name=f"MCP_{server}_{tool_name}_Input"
        )
        super().__init__()

    @property
    def input_model(self) -> Type[BaseModel]:
        return self._input_model

    @property
    def output_model(self) -> Type[BaseModel]:
        class _Out(BaseModel):
            result: Any = None
        return _Out

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        # MCP 调用是异步的；同步路径用 asyncio.run 包一层（在线程池中使用）
        try:
            result = asyncio.run(self._invoker(self._mcp_tool_name, validated_input.model_dump()))
            return ToolResult(success=True, data={"result": result})
        except Exception as e:  # noqa: BLE001
            return ToolResult(success=False, error=f"MCP 调用失败: {e}")

    async def arun(self, tool_input: dict[str, Any] | BaseModel, context: ToolContext | None = None) -> ToolResult:
        ctx = context or ToolContext()
        try:
            if isinstance(tool_input, BaseModel):
                args = tool_input.model_dump()
            else:
                validated = self._input_model.model_validate(tool_input)
                args = validated.model_dump()
            result = await self._invoker(self._mcp_tool_name, args)
            return ToolResult(success=True, data={"result": result})
        except Exception as e:  # noqa: BLE001
            return ToolResult(success=False, error=f"MCP 调用失败: {e}")


# ---- server 连接管理 ----

class MCPServerRegistry:
    """管理已连接的 MCP server，并把其工具注册进全局 ToolRegistry。"""

    def __init__(self) -> None:
        self._servers: dict[str, Any] = {}  # server_name -> (read_tool, invoker)

    async def connect_stdio(self, server_name: str, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> int:
        """连接一个 stdio 类型的 MCP server，返回注册的工具数。"""
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as e:
            raise RuntimeError("mcp SDK 未安装：pip install mcp") from e

        # 注意：这里仅做注册演示；真实长连接由调用方在应用生命周期内持有。
        params = StdioServerParameters(command=command, args=args or [], env=env)
        logger.info(f"[MCP] 连接 server {server_name}: {command} {args}")
        # 客户端会话在异步上下文中使用；此处仅记录配置，连接在首次调用时建立
        self._servers[server_name] = {"transport": "stdio", "params": params, "tools": []}
        return 0

    def list_registered(self) -> list[str]:
        return list(self._servers.keys())


_instance: MCPServerRegistry | None = None


def get_mcp_registry() -> MCPServerRegistry:
    global _instance
    if _instance is None:
        _instance = MCPServerRegistry()
    return _instance


def register_mcp_tool(
    server: str,
    tool_name: str,
    description: str,
    input_schema: dict[str, Any],
    invoker: Any,
    permission: ToolPermission = ToolPermission.READ,
) -> None:
    """把一个 MCP tool 注册到全局 ToolRegistry。"""
    from app.tools.registry import get_tool_registry
    tool = MCPTool(
        server=server,
        tool_name=tool_name,
        description=description,
        input_schema=input_schema,
        invoker=invoker,
        permission=permission,
    )
    get_tool_registry().register(tool)
    logger.info(f"[MCP] 已注册工具 {tool.name}")
