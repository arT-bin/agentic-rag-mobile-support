from dataclasses import dataclass, field

from app.models.schemas import SearchResult


@dataclass
class AgentState:
    question: str
    session_id: str | None = None
    trace_id: str | None = None
    intent: dict = field(default_factory=dict)
    route: str = ""
    selected_tool: str | None = None
    tool_args: dict = field(default_factory=dict)
    query_rewrites: list[str] = field(default_factory=list)
    retrieval_candidates: list[SearchResult] = field(default_factory=list)
    retrieved: list[SearchResult] = field(default_factory=list)
    packed_context: list[SearchResult] = field(default_factory=list)
    context_pack: dict = field(default_factory=dict)
    followup: str | None = None
    tool_results: list[dict] = field(default_factory=list)
    answer: str = ""
    trace: dict = field(default_factory=dict)
    trace_events: list[dict] = field(default_factory=list)
    need_followup: bool = False
    followup_question: str | None = None
    low_relevance_warning: bool = False
