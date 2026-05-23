import logging
import re
import time

from app.core.config import Settings
from app.infra_ai.llm.router import ModelRoutingPolicy
from app.infra_ai.rerank.client import RerankClient
from app.monitoring.metrics import MetricsCollector
from app.models.schemas import SearchResult
from app.services.agent.state import AgentState
from app.services.embeddings import EmbeddingClient
from app.services.llm import LLMClient
from app.services.mcp.factory import build_mcp_client
from app.services.memory.window import ConversationMemory
from app.services.rag.postprocessor.pipeline import RetrievalPostProcessor
from app.services.rag.retriever.hybrid import HybridRetriever
from app.services.trace import TraceRecorder
from app.services.vector_store import QdrantVectorStore

logger = logging.getLogger(__name__)

SERVICE_CENTER_KEYWORDS = ("服务中心", "服务网点", "授权服务", "门店", "售后点", "维修点", "到店", "附近", "周围", "地址", "在哪")
TICKET_KEYWORDS = ("工单", "报修", "创建", "预约维修", "寄修")
ORDER_KEYWORDS = ("订单", "进度", "物流", "维修进度")
WARRANTY_KEYWORDS = ("保修", "退换", "三包")
REPAIR_FLOW_KEYWORDS = ("维修", "寄修", "检测")
FAULT_PATTERN = re.compile(r"发热|充电|黑屏|卡顿|闪退|信号|屏幕|相机|声音|麦克风|指纹")


def detect_intent(question: str) -> dict:
    text = question.strip()
    if any(token in text for token in SERVICE_CENTER_KEYWORDS):
        return {"intent": "工具调用", "sub_intent": "服务中心查询", "confidence": 0.92}
    if any(token in text for token in TICKET_KEYWORDS):
        return {"intent": "工具调用", "sub_intent": "工单创建", "confidence": 0.86}
    if any(token in text for token in ORDER_KEYWORDS):
        return {"intent": "工具调用", "sub_intent": "订单查询", "confidence": 0.85}
    if any(token in text for token in WARRANTY_KEYWORDS):
        return {"intent": "知识库查询", "sub_intent": "政策咨询", "confidence": 0.82}
    if any(token in text for token in REPAIR_FLOW_KEYWORDS):
        return {"intent": "知识库查询", "sub_intent": "维修流程", "confidence": 0.8}
    if FAULT_PATTERN.search(text):
        return {"intent": "知识库查询", "sub_intent": "故障诊断", "confidence": 0.88}
    if len(text) < 6:
        return {"intent": "澄清", "sub_intent": "信息不足", "confidence": 0.55}
    return {"intent": "知识库查询", "sub_intent": "产品使用", "confidence": 0.65}


def extract_location(question: str) -> dict[str, str]:
    city = _extract_city(question)
    location = question
    patterns = [
        r"我在(?P<location>.+?)(?:，|,|。|附近|周围|这周围|最近|有吗|在哪)",
        r"我住在(?P<location>.+?)(?:，|,|。|附近|周围|这周围|最近|有吗|在哪)",
        r"(?P<location>.+?)(?:附近|周围|这周围|最近)",
    ]
    for pattern in patterns:
        match = re.search(pattern, question)
        if match:
            location = match.group("location").strip()
            break
    return {"city": city, "location": location, "query": question}


def _extract_city(question: str) -> str:
    aliases = {
        "北京": ("北京", "北航", "海淀", "学院路", "五道口", "中关村"),
        "沈阳": ("沈阳", "东北大学"),
        "上海": ("上海",),
        "广州": ("广州",),
        "深圳": ("深圳",),
        "杭州": ("杭州",),
        "南京": ("南京",),
        "成都": ("成都",),
        "武汉": ("武汉",),
        "西安": ("西安",),
        "天津": ("天津",),
        "重庆": ("重庆",),
    }
    for city, tokens in aliases.items():
        if any(token in question for token in tokens):
            return city
    match = re.search(r"(?P<city>[\u4e00-\u9fa5]{2,8})市", question)
    if match:
        return match.group("city")
    return ""


class AgentNodes:
    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingClient,
        llm: LLMClient,
        vector_store: QdrantVectorStore,
    ):
        self.settings = settings
        self.llm = llm
        self.retriever = HybridRetriever(settings, embeddings, vector_store)
        self.postprocessor = RetrievalPostProcessor(RerankClient(settings))
        self.memory = ConversationMemory(settings)
        self.mcp_client = build_mcp_client(settings)
        self.trace_recorder = TraceRecorder(settings)
        self.model_policy = ModelRoutingPolicy(settings)

    async def intent_node(self, state: AgentState) -> AgentState:
        state.intent = detect_intent(state.question)
        state.trace["intent"] = state.intent
        return state

    async def query_rewrite_node(self, state: AgentState) -> AgentState:
        rewrites = self._rewrite_query(state.question)
        state.query_rewrites = rewrites
        state.trace["query_rewrite"] = {"original": state.question, "rewrites": rewrites}
        MetricsCollector.record_query_rewrite("rule_fallback")
        return state

    async def retrieval_node(self, state: AgentState) -> AgentState:
        queries = [state.question, *state.query_rewrites]
        merged: dict[str, SearchResult] = {}
        for query in queries:
            candidates = await self.retriever.search(query, limit=20, strategy="hybrid")
            for item in candidates:
                existing = merged.get(item.chunk_id)
                if existing is None or item.score > existing.score:
                    merged[item.chunk_id] = item
        state.retrieval_candidates = sorted(merged.values(), key=lambda item: item.score, reverse=True)
        state.trace["retrieval"] = {
            "strategy": "hybrid",
            "queries": queries,
            "candidates": len(state.retrieval_candidates),
            "top_documents": [
                {"title": item.title, "score": round(item.score, 4), "snippet": item.text[:80]}
                for item in state.retrieval_candidates[:3]
            ],
        }
        return state

    async def postprocess_node(self, state: AgentState) -> AgentState:
        state.retrieved = await self.postprocessor.run(state.question, state.retrieval_candidates, top_k=5)
        scores = [round(item.score, 4) for item in state.retrieved]
        state.trace["postprocess"] = {
            "input": len(state.retrieval_candidates),
            "final": len(state.retrieved),
            "score_summary": {
                "min": min(scores) if scores else None,
                "max": max(scores) if scores else None,
                "count": len(scores),
            },
        }
        state.packed_context, state.context_pack = self._pack_context(state.retrieved)
        state.trace["context_pack"] = state.context_pack
        return state

    async def relevance_check_node(self, state: AgentState) -> AgentState:
        if not state.retrieved:
            state.low_relevance_warning = True
            state.need_followup = True
            state.followup_question = "您能详细描述一下遇到的问题吗？例如具体故障现象、手机型号、系统版本等。"
            state.trace["low_relevance_warning"] = True
            MetricsCollector.record_low_relevance()
            self._record_low_relevance_event(state, "empty_results", 0.0)
            return state
        max_score = max(item.score for item in state.retrieved)
        state.trace["max_relevance_score"] = max_score
        if max_score < self.settings.min_relevance_score:
            logger.warning("retrieval relevance too low: max_score=%s query=%s", max_score, state.question)
            state.low_relevance_warning = True
            state.need_followup = True
            state.followup_question = "您能提供更多细节吗？比如故障现象、手机型号、系统版本、问题开始时间。"
            state.retrieved = []
            state.packed_context = []
            state.trace["low_relevance_warning"] = True
            MetricsCollector.record_low_relevance()
            self._record_low_relevance_event(state, "score_below_threshold", max_score)
        return state

    async def clarify_node(self, state: AgentState) -> AgentState:
        if state.intent.get("sub_intent") == "故障诊断" and len(state.question) < 12:
            state.followup = "请补充手机型号、系统版本、故障出现时间，以及是否摔落或进液。"
        elif not state.retrieved and state.intent.get("intent") != "工具调用":
            state.followup = "我没有找到足够相关的资料，请补充更具体的故障现象。"
        state.need_followup = True
        state.followup_question = state.followup or "请补充更多信息，我再继续帮您判断。"
        state.trace["followup"] = state.followup
        return state

    async def tool_select_node(self, state: AgentState) -> AgentState:
        sub_intent = state.intent.get("sub_intent")
        if sub_intent == "服务中心查询":
            state.selected_tool = "service_center_query"
            state.tool_args = {**extract_location(state.question), "radius": 10000}
        elif sub_intent == "工单创建":
            state.selected_tool = "ticket_create"
            state.tool_args = {"summary": state.question}
        elif sub_intent == "订单查询":
            state.selected_tool = "order_query"
            state.tool_args = {}
        state.trace["tool_select"] = {"tool": state.selected_tool, "arguments": state.tool_args}
        return state

    async def mcp_tool_call_node(self, state: AgentState) -> AgentState:
        if not state.selected_tool:
            return state
        started = time.perf_counter()
        result = self.mcp_client.call_tool(state.selected_tool, state.tool_args)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        state.tool_results.append(result)
        state.trace["tools"] = state.tool_results
        if state.trace_id:
            self.trace_recorder.record_event(
                state.trace_id,
                state.session_id,
                step="tool_call",
                node=state.selected_tool,
                status="success" if result.get("ok", True) else "error",
                input_summary=state.question,
                output_summary=str(result)[:240],
                tool_name=state.selected_tool,
                tool_args=state.tool_args,
                tool_result=result,
                latency_ms=latency_ms,
            )
        return state

    async def answer_node(self, state: AgentState) -> AgentState:
        route_intent = state.route or self._intent_route_key(state.intent.get("intent", ""))
        sub_intent = state.intent.get("sub_intent", "")
        selected_model = self.model_policy.select(route_intent, sub_intent, self.llm.circuit_state())
        model_reason = self.model_policy.last_reason
        state.trace["model_selected"] = {"model": selected_model, "reason": model_reason}
        if state.trace_id:
            self.trace_recorder.record_event(
                state.trace_id,
                state.session_id,
                step="model_selected",
                node="answer",
                status="success",
                output_summary=f"{selected_model}: {model_reason}",
                metadata={"model": selected_model, "reason": model_reason, "intent": route_intent, "sub_intent": sub_intent},
                event_type="model_selected",
            )

        if state.intent.get("sub_intent") == "服务中心查询":
            state.answer = self._service_center_answer(state)
            state.low_relevance_warning = False
            state.need_followup = bool(state.need_followup)
            self._save_memory(state)
            return state

        if not state.retrieved:
            state.answer = (
                "抱歉，我在知识库中没有找到与您问题相关的信息。您可以：\n"
                "1. 换个方式描述问题\n"
                "2. 提供更多细节信息\n"
                "3. 联系人工客服获取帮助"
            )
            state.need_followup = True
            state.followup_question = state.followup_question or "您能详细描述一下遇到的问题吗？比如具体故障现象、手机型号、系统版本等。"
            state.low_relevance_warning = True
            state.trace["low_relevance_warning"] = True
            return state

        started = time.perf_counter()
        llm_result = await self.llm.answer_with_usage(
            state.question,
            state.packed_context or state.retrieved,
            model=selected_model,
        )
        state.answer = llm_result["text"]
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        usage = llm_result.get("usage", {})
        usage_model = usage.get("model") or self.settings.llm_model
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        cost_cny = self._calculate_llm_cost(usage_model, input_tokens, output_tokens)
        state.trace["llm"] = {
            "model": usage_model,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_cny": cost_cny,
            "fallback_enabled": bool(llm_result.get("fallback")),
        }
        MetricsCollector.record_llm_usage(usage_model, input_tokens, output_tokens, cost_cny)
        if state.trace_id:
            self.trace_recorder.record_event(
                state.trace_id,
                state.session_id,
                step="llm_call",
                node="answer",
                status="success",
                input_summary=f"chunks={len(state.packed_context or state.retrieved)}",
                output_summary=state.answer,
                latency_ms=latency_ms,
                metadata=state.trace["llm"],
            )
            self.trace_recorder.record_event(
                state.trace_id,
                state.session_id,
                step="llm_usage",
                node="answer",
                status="success",
                output_summary=f"{usage_model}: input={input_tokens}, output={output_tokens}, cost={cost_cny}",
                metadata={
                    "model": usage_model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cost_cny": cost_cny,
                },
                event_type="llm_usage",
            )
            if not self.settings.dashscope_api_key:
                self.trace_recorder.record_event(
                    state.trace_id,
                    state.session_id,
                    step="fallback",
                    node="llm",
                    status="success",
                    output_summary="DashScope key not configured; local fallback answer used.",
                    metadata={"model": usage_model},
                )
        if state.followup:
            state.answer = f"{state.answer}\n\n需要补充：{state.followup}"
        if state.tool_results:
            state.answer = f"{state.answer}\n\n工具结果：{state.tool_results}"
        self._save_memory(state)
        return state

    async def trace_finalize_node(self, state: AgentState) -> AgentState:
        state.trace["trace_id"] = state.trace_id
        state.trace["session_id"] = state.session_id
        state.trace["route"] = state.route
        if state.trace_id:
            trace = self.trace_recorder.get_trace(state.trace_id)
            state.trace_events = trace.get("events", []) if trace else []
            state.trace["events"] = state.trace_events
        return state

    def _service_center_answer(self, state: AgentState) -> str:
        result = state.tool_results[0] if state.tool_results else {}
        centers = result.get("centers", [])
        location = result.get("location") or extract_location(state.question)["location"]
        if not centers:
            state.need_followup = True
            state.followup_question = "请补充更具体的位置，例如区、街道、学校或商圈名称。"
            return "我没有查询到匹配的服务中心。请提供更具体的位置，我再帮您查附近网点。"

        lines = [f"已根据“{location}”为您查询附近荣耀授权服务中心："]
        for index, center in enumerate(centers[:3], 1):
            distance = center.get("distance_km")
            distance_text = f"，约 {distance} km" if distance is not None else ""
            lines.append(
                f"{index}. {center.get('name')}（{center.get('area', result.get('city', '未知区域'))}{distance_text}）\n"
                f"   地址：{center.get('address')}\n"
                f"   营业时间：{center.get('hours')}\n"
                f"   电话：{center.get('phone')}"
            )
        lines.append("建议到店前先电话确认营业时间、备件和是否需要预约。")
        return "\n".join(lines)

    def _save_memory(self, state: AgentState) -> None:
        if not state.session_id:
            return
        sources = [item.model_dump() for item in state.retrieved]
        self.memory.append(state.session_id, "user", state.question)
        self.memory.append(state.session_id, "assistant", state.answer, sources=sources)

    def _rewrite_query(self, question: str) -> list[str]:
        text = question.strip()
        rewrites: list[str] = []
        if len(text) <= 12 or any(token in text for token in ("怎么办", "咋办", "如何处理", "怎么修")):
            if "发热" in text:
                rewrites.extend(["手机发热原因 排查", "荣耀手机发烫 处理建议", "手机温度高 售后排查"])
            elif "充电" in text:
                rewrites.extend(["手机充电异常 排查", "荣耀手机充电慢 处理建议", "充电器 数据线 接口检查"])
            elif "黑屏" in text:
                rewrites.extend(["手机黑屏无法开机 排查", "屏幕不亮 强制重启 售后"])
            elif "卡" in text or "卡顿" in text:
                rewrites.extend(["手机卡顿 清理存储 后台应用", "系统运行慢 排查"])
            else:
                rewrites.append(f"荣耀手机售后 {text} 处理建议")
        return rewrites[:3]

    def _pack_context(self, results: list[SearchResult], token_budget: int = 1200) -> tuple[list[SearchResult], dict]:
        packed: list[SearchResult] = []
        used_tokens = 0
        for item in results:
            estimated = max(len(item.text) // 2, 1)
            if packed and used_tokens + estimated > token_budget:
                break
            packed.append(item)
            used_tokens += estimated
        return packed, {
            "chunk_count": len(packed),
            "estimated_tokens": used_tokens,
            "token_budget": token_budget,
            "chunk_ids": [item.chunk_id for item in packed],
        }

    def _record_low_relevance_event(self, state: AgentState, reason: str, score: float) -> None:
        if not state.trace_id:
            return
        self.trace_recorder.record_event(
            state.trace_id,
            state.session_id,
            step="low_relevance",
            node="relevance_check",
            status="success",
            input_summary=state.question,
            output_summary=state.followup_question,
            metadata={"reason": reason, "score": score, "threshold": self.settings.min_relevance_score},
        )

    def _calculate_llm_cost(self, model: str, input_tokens: int, output_tokens: int) -> float | None:
        pricing = {
            "qwen-plus": {"input": 0.0008 / 1000, "output": 0.002 / 1000},
            "qwen-turbo": {"input": 0.0003 / 1000, "output": 0.0006 / 1000},
        }
        if model not in pricing:
            return None
        cost = input_tokens * pricing[model]["input"] + output_tokens * pricing[model]["output"]
        return round(cost, 6)

    def _intent_route_key(self, intent: str) -> str:
        mapping = {"工具调用": "tool", "澄清": "clarify", "知识库查询": "rag"}
        return mapping.get(intent, "rag")
