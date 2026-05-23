import time
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.core.config import Settings
from app.models.schemas import SearchResult
from app.monitoring.metrics import MetricsCollector
from app.services.agent.nodes import AgentNodes
from app.services.agent.state import AgentState
from app.services.embeddings import EmbeddingClient
from app.services.llm import LLMClient
from app.services.trace import TraceRecorder, new_trace_id
from app.services.vector_store import QdrantVectorStore


class GraphState(TypedDict):
    state: AgentState


class SupportAgent:
    """LangGraph-based agent flow with conditional tool/RAG/clarify routing."""

    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingClient,
        llm: LLMClient,
        vector_store: QdrantVectorStore,
    ):
        self.settings = settings
        self.nodes = AgentNodes(settings, embeddings, llm, vector_store)
        self.trace_recorder = TraceRecorder(settings)
        self.graph = self._build_graph()

    async def run(self, question: str, session_id: str | None = None) -> AgentState:
        trace_id = new_trace_id()
        started = time.perf_counter()
        state = AgentState(question=question, session_id=session_id, trace_id=trace_id)
        state.trace = {"trace_id": trace_id, "session_id": session_id}
        self.trace_recorder.start_trace(trace_id, session_id, question)
        try:
            result = await self.graph.ainvoke({"state": state})
            final_state = result["state"]
            self.trace_recorder.finalize_trace(
                trace_id,
                "success",
                round((time.perf_counter() - started) * 1000, 2),
            )
            final_state = await self.nodes.trace_finalize_node(final_state)
            return final_state
        except Exception as exc:
            self.trace_recorder.record_event(
                trace_id,
                session_id,
                step="error",
                node="agent",
                status="error",
                input_summary=question,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            self.trace_recorder.finalize_trace(
                trace_id,
                "error",
                round((time.perf_counter() - started) * 1000, 2),
            )
            raise

    def _build_graph(self):
        graph = StateGraph(GraphState)
        graph.add_node("intent", self._node("intent", self.nodes.intent_node))
        graph.add_node("query_rewrite", self._node("query_rewrite", self.nodes.query_rewrite_node))
        graph.add_node("retrieve", self._node("retrieve", self.nodes.retrieval_node))
        graph.add_node("postprocess", self._node("postprocess", self.nodes.postprocess_node))
        graph.add_node("relevance_check", self._node("relevance_check", self.nodes.relevance_check_node))
        graph.add_node("tool_select", self._node("tool_select", self.nodes.tool_select_node))
        graph.add_node("mcp_tool_call", self._node("mcp_tool_call", self.nodes.mcp_tool_call_node))
        graph.add_node("clarify", self._node("clarify", self.nodes.clarify_node))
        graph.add_node("answer", self._node("answer", self.nodes.answer_node))
        graph.add_node("trace_finalize", self._node("trace_finalize", self.nodes.trace_finalize_node))

        graph.set_entry_point("intent")
        graph.add_conditional_edges(
            "intent",
            self._route_by_intent,
            {
                "tool": "tool_select",
                "rag": "query_rewrite",
                "clarify": "clarify",
            },
        )
        graph.add_edge("tool_select", "mcp_tool_call")
        graph.add_edge("mcp_tool_call", "answer")
        graph.add_edge("query_rewrite", "retrieve")
        graph.add_edge("retrieve", "postprocess")
        graph.add_edge("postprocess", "relevance_check")
        graph.add_edge("relevance_check", "answer")
        graph.add_edge("clarify", "answer")
        graph.add_edge("answer", "trace_finalize")
        graph.add_edge("trace_finalize", END)
        return graph.compile()

    def _node(self, node_name: str, handler):
        async def wrapped(graph_state: GraphState) -> GraphState:
            state = graph_state["state"]
            started = time.perf_counter()
            self.trace_recorder.record_event(
                state.trace_id or "",
                state.session_id,
                step="node",
                node=node_name,
                status="start",
                input_summary=state.question,
            )
            try:
                next_state = await handler(state)
            except Exception as exc:
                latency = time.perf_counter() - started
                MetricsCollector.record_agent_node(node_name, "error", latency)
                self.trace_recorder.record_event(
                    state.trace_id or "",
                    state.session_id,
                    step="node",
                    node=node_name,
                    status="error",
                    latency_ms=round(latency * 1000, 2),
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                )
                raise
            latency = time.perf_counter() - started
            MetricsCollector.record_agent_node(node_name, "success", latency)
            self.trace_recorder.record_event(
                next_state.trace_id or "",
                next_state.session_id,
                step="node",
                node=node_name,
                status="success",
                input_summary=state.question,
                output_summary=self._node_output_summary(next_state, node_name),
                latency_ms=round(latency * 1000, 2),
            )
            return {"state": next_state}

        return wrapped

    def _route_by_intent(self, graph_state: GraphState) -> str:
        state = graph_state["state"]
        intent = state.intent.get("intent")
        if intent == "工具调用":
            state.route = "tool"
        elif intent == "澄清":
            state.route = "clarify"
        else:
            state.route = "rag"
        MetricsCollector.record_langgraph_path(state.route)
        self.trace_recorder.record_event(
            state.trace_id or "",
            state.session_id,
            step="route",
            node="route_by_intent",
            status="success",
            input_summary=str(state.intent),
            output_summary=state.route,
        )
        return state.route

    def _node_output_summary(self, state: AgentState, node_name: str) -> str:
        if node_name == "intent":
            return str(state.intent)
        if node_name == "query_rewrite":
            return str(state.query_rewrites)
        if node_name == "retrieve":
            return f"candidates={len(state.retrieval_candidates)}"
        if node_name == "postprocess":
            return f"final={len(state.retrieved)} packed={state.context_pack.get('chunk_count', 0)}"
        if node_name == "relevance_check":
            return f"low_relevance={state.low_relevance_warning}"
        if node_name == "tool_select":
            return str({"tool": state.selected_tool, "arguments": state.tool_args})
        if node_name == "mcp_tool_call":
            return str(state.tool_results[-1] if state.tool_results else {})
        if node_name == "answer":
            return state.answer[:240]
        return "ok"


def citations(results: list[SearchResult]) -> list[dict]:
    return [
        {
            "doc_id": item.doc_id,
            "chunk_id": item.chunk_id,
            "title": item.title,
            "score": item.score,
            "source_url": item.source_url,
        }
        for item in results
    ]
