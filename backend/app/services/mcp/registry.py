import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.monitoring.metrics import MetricsCollector


class Tool(Protocol):
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]

    def run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    inputSchema: dict[str, Any]
    output: dict[str, Any]


class MCPToolRegistry:
    def __init__(self):
        self.tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def run(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.tools:
            return {"ok": False, "error": f"tool {name} not registered"}
        return self.tools[name].run(arguments)

    def list_specs(self) -> list[MCPToolSpec]:
        return [
            MCPToolSpec(
                name=tool.name,
                description=getattr(tool, "description", ""),
                inputSchema=getattr(tool, "input_schema", {"type": "object"}),
                output=getattr(tool, "output_schema", {"type": "object"}),
            )
            for tool in self.tools.values()
        ]


class MCPProtocolServer:
    """Small MCP-compatible JSON-RPC server for in-process and HTTP use."""

    protocol_version = "2024-11-05"

    def __init__(self, registry: MCPToolRegistry):
        self.registry = registry

    def tools_list(self) -> dict[str, Any]:
        return {
            "tools": [
                {
                    "name": spec.name,
                    "description": spec.description,
                    "inputSchema": spec.inputSchema,
                    "output": spec.output,
                }
                for spec in self.registry.list_specs()
            ]
        }

    def tools_call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        started = time.perf_counter()
        arguments = arguments or {}
        try:
            result = self.registry.run(name, arguments)
            status = "success" if result.get("ok", True) else "error"
            MetricsCollector.record_mcp_tool(name, status, time.perf_counter() - started)
            return {
                "content": [{"type": "json", "json": result}],
                "isError": status == "error",
                "structuredContent": result,
            }
        except Exception as exc:
            MetricsCollector.record_mcp_tool(name, "error", time.perf_counter() - started, type(exc).__name__)
            return {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
                "structuredContent": {"ok": False, "error": str(exc), "error_type": type(exc).__name__},
            }

    def handle(self, payload: dict[str, Any]) -> dict[str, Any]:
        request_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        try:
            if method == "tools/list":
                result = self.tools_list()
            elif method == "tools/call":
                result = self.tools_call(params.get("name"), params.get("arguments") or {})
            else:
                raise ValueError(f"unsupported MCP method: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": str(exc), "type": type(exc).__name__},
            }


class MCPProtocolClient:
    """MCP client used by the Agent. It speaks JSON-RPC to the server object."""

    def __init__(self, server: MCPProtocolServer):
        self.server = server
        self._request_id = 0

    def list_tools(self) -> list[dict[str, Any]]:
        response = self._request("tools/list", {})
        return response["tools"]

    def tools_list(self) -> list[dict[str, Any]]:
        return self.list_tools()

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        response = self._request("tools/call", {"name": name, "arguments": arguments})
        return response.get("structuredContent") or {}

    def tools_call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.call_tool(name, arguments)

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._request_id += 1
        response = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": self._request_id,
                "method": method,
                "params": params,
            }
        )
        if "error" in response:
            raise RuntimeError(response["error"]["message"])
        return response["result"]
