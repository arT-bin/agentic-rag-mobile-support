from typing import Any


class OrderQueryTool:
    name = "order_query"
    description = "当用户需要查询订单、维修进度或物流状态时使用。"
    input_schema = {
        "type": "object",
        "properties": {
            "order_id": {"type": "string", "description": "订单号或维修单号"},
        },
    }
    output_schema = {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "order_id": {"type": "string"},
            "status": {"type": "string"},
        },
    }

    def run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "order_id": arguments.get("order_id", "demo-order"),
            "status": "待用户补充订单号后查询真实进度",
        }
