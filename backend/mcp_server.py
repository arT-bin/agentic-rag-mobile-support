import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.core.config import get_settings
from app.services.mcp.order import OrderQueryTool
from app.services.mcp.service_center import ServiceCenterQueryTool
from app.services.mcp.ticket import TicketCreateTool


settings = get_settings()
mcp = FastMCP(
    "phone-support-agent-mcp",
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8001")),
)

service_center_tool = ServiceCenterQueryTool(settings)
ticket_tool = TicketCreateTool()
order_tool = OrderQueryTool()


@mcp.tool(
    name=service_center_tool.name,
    description=service_center_tool.description,
)
def service_center_query(
    query: str,
    city: str = "",
    location: str = "",
    radius: int = 10000,
) -> dict[str, Any]:
    """Query HONOR service centers with AMap first and local fallback second."""
    return service_center_tool.run(
        {
            "city": city,
            "location": location or query,
            "query": query,
            "radius": radius,
        }
    )


@mcp.tool(
    name=ticket_tool.name,
    description=ticket_tool.description,
)
def ticket_create(summary: str, priority: str = "normal") -> dict[str, Any]:
    """Create a support ticket."""
    return ticket_tool.run({"summary": summary, "priority": priority})


@mcp.tool(
    name=order_tool.name,
    description=order_tool.description,
)
def order_query(order_id: str = "demo-order") -> dict[str, Any]:
    """Query an order or repair progress."""
    return order_tool.run({"order_id": order_id})


if __name__ == "__main__":
    mcp.run(transport="sse")
