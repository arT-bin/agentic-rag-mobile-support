from contextvars import ContextVar
from dataclasses import dataclass
from uuid import uuid4


@dataclass
class RequestContext:
    trace_id: str
    user_id: str | None = None


_context: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def get_context() -> RequestContext:
    context = _context.get()
    if context is None:
        context = RequestContext(trace_id=str(uuid4()))
        _context.set(context)
    return context


def set_context(context: RequestContext) -> None:
    _context.set(context)
