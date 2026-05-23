import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from mcp import ClientSession
from mcp.client.sse import sse_client

from app.core.config import Settings
from app.services.mcp.order import OrderQueryTool
from app.services.mcp.registry import MCPProtocolClient, MCPProtocolServer, MCPToolRegistry
from app.services.mcp.service_center import ServiceCenterQueryTool
from app.services.mcp.ticket import TicketCreateTool


def build_mcp_server(settings: Settings) -> MCPProtocolServer:
    registry = MCPToolRegistry()
    registry.register(ServiceCenterQueryTool(settings))
    registry.register(TicketCreateTool())
    registry.register(OrderQueryTool())
    return MCPProtocolServer(registry)


class MCPSSEClient:
    """Official MCP SDK SSE client with a synchronous facade for Agent nodes."""

    def __init__(self, endpoint: str = "http://localhost:8001/sse"):
        self.endpoint = endpoint

    def tools_list(self) -> list[dict[str, Any]]:
        return self._run(self._tools_list_async())

    def list_tools(self) -> list[dict[str, Any]]:
        return self.tools_list()

    def tools_call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._run(self._tools_call_async(name, arguments))

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.tools_call(name, arguments)

    async def _tools_list_async(self) -> list[dict[str, Any]]:
        async with sse_client(self.endpoint) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                return [
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "inputSchema": tool.inputSchema or {"type": "object"},
                        "output": getattr(tool, "outputSchema", None) or {"type": "object"},
                    }
                    for tool in result.tools
                ]

    async def _tools_call_async(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with sse_client(self.endpoint) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                structured = getattr(result, "structuredContent", None)
                if isinstance(structured, dict):
                    return structured
                for item in result.content:
                    json_value = getattr(item, "json", None)
                    if isinstance(json_value, dict):
                        return json_value
                    text_value = getattr(item, "text", None)
                    if text_value:
                        return {"ok": not result.isError, "text": text_value}
                return {"ok": not result.isError, "content": [str(item) for item in result.content]}

    def _run(self, coro):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(coro)).result()


def build_mcp_client(settings: Settings) -> MCPProtocolClient | MCPSSEClient:
    if settings.mcp_mode == "sse":
        return MCPSSEClient(settings.mcp_sse_url)
    return MCPProtocolClient(build_mcp_server(settings))
