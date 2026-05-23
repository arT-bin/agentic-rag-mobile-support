from typing import Any

from app.framework.distributed_id.snowflake import snowflake


class TicketCreateTool:
    name = "ticket_create"
    description = "当用户需要创建售后工单、报修或预约维修时使用。"
    input_schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "工单摘要"},
            "priority": {"type": "string", "enum": ["low", "normal", "high"], "default": "normal"},
        },
        "required": ["summary"],
    }
    output_schema = {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "ticket_id": {"type": "string"},
            "priority": {"type": "string"},
            "summary": {"type": "string"},
        },
    }

    def run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "ticket_id": snowflake.next_id(),
            "priority": arguments.get("priority", "normal"),
            "summary": arguments.get("summary", "手机售后诊断工单"),
        }
