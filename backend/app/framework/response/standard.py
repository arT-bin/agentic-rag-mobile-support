from typing import Any


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"success": True, "message": message, "data": data}


def fail(code: str, message: str) -> dict[str, Any]:
    return {"success": False, "code": code, "message": message}
