from prometheus_client import Counter, Gauge, Histogram

request_count = Counter(
    "rag_request_total",
    "Total number of requests",
    ["endpoint", "method", "status"],
)

request_latency = Histogram(
    "rag_request_latency_seconds",
    "Request latency in seconds",
    ["endpoint"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0],
)

error_count = Counter(
    "rag_error_total",
    "Total number of errors",
    ["endpoint", "error_type"],
)

cache_hit = Counter(
    "rag_cache_hit_total",
    "Total number of cache hits",
    ["cache_type"],
)

cache_miss = Counter(
    "rag_cache_miss_total",
    "Total number of cache misses",
    ["cache_type"],
)

token_usage = Counter(
    "rag_token_usage_total",
    "Total number of tokens used",
    ["model", "type"],
)

cost_total = Counter(
    "rag_cost_total_yuan",
    "Total cost in yuan",
    ["model"],
)

llm_tokens_total = Counter(
    "rag_llm_tokens_total",
    "Precise LLM token usage",
    ["model", "token_type"],
)

llm_cost_cny_total = Counter(
    "rag_llm_cost_cny_total",
    "Precise LLM cost in CNY",
    ["model"],
)

active_requests = Gauge(
    "rag_active_requests",
    "Number of active requests",
    ["endpoint"],
)

retrieval_results = Histogram(
    "rag_retrieval_results_count",
    "Number of retrieval results",
    ["strategy"],
    buckets=[0, 1, 5, 10, 20, 50, 100],
)

rerank_score = Histogram(
    "rag_rerank_score",
    "Rerank score distribution",
    buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
)

agent_node_latency = Histogram(
    "rag_agent_node_latency_seconds",
    "Agent LangGraph node latency in seconds",
    ["node", "status"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0],
)

mcp_tool_calls = Counter(
    "rag_mcp_tool_call_total",
    "MCP tool call count",
    ["tool", "status"],
)

mcp_tool_latency = Histogram(
    "rag_mcp_tool_latency_seconds",
    "MCP tool call latency in seconds",
    ["tool", "status"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0],
)

mcp_tool_errors = Counter(
    "rag_mcp_tool_error_total",
    "MCP tool error count",
    ["tool", "error_type"],
)

query_rewrite_total = Counter(
    "rag_query_rewrite_total",
    "Query rewrite count",
    ["strategy"],
)

low_relevance_total = Counter(
    "rag_low_relevance_total",
    "Low relevance answer count",
)

langgraph_path_total = Counter(
    "rag_langgraph_path_total",
    "LangGraph route path count",
    ["path"],
)


class MetricsCollector:
    @staticmethod
    def record_request(endpoint: str, method: str, status: int, latency: float) -> None:
        request_count.labels(endpoint=endpoint, method=method, status=str(status)).inc()
        request_latency.labels(endpoint=endpoint).observe(latency)

    @staticmethod
    def record_error(endpoint: str, error_type: str) -> None:
        error_count.labels(endpoint=endpoint, error_type=error_type).inc()

    @staticmethod
    def record_cache_hit(cache_type: str) -> None:
        cache_hit.labels(cache_type=cache_type).inc()

    @staticmethod
    def record_cache_miss(cache_type: str) -> None:
        cache_miss.labels(cache_type=cache_type).inc()

    @staticmethod
    def record_token_usage(model: str, input_tokens: int, output_tokens: int) -> None:
        token_usage.labels(model=model, type="input").inc(max(input_tokens, 0))
        token_usage.labels(model=model, type="output").inc(max(output_tokens, 0))

    @staticmethod
    def record_cost(model: str, cost: float) -> None:
        cost_total.labels(model=model).inc(max(cost, 0.0))

    @staticmethod
    def record_llm_usage(model: str, input_tokens: int, output_tokens: int, cost_cny: float | None = None) -> None:
        llm_tokens_total.labels(model=model, token_type="input").inc(max(input_tokens, 0))
        llm_tokens_total.labels(model=model, token_type="output").inc(max(output_tokens, 0))
        if cost_cny is not None:
            llm_cost_cny_total.labels(model=model).inc(max(cost_cny, 0.0))

    @staticmethod
    def record_retrieval_results(strategy: str, count: int) -> None:
        retrieval_results.labels(strategy=strategy).observe(count)

    @staticmethod
    def record_rerank_score(score: float) -> None:
        rerank_score.observe(max(0.0, min(float(score), 1.0)))

    @staticmethod
    def record_agent_node(node: str, status: str, latency_seconds: float) -> None:
        agent_node_latency.labels(node=node, status=status).observe(max(latency_seconds, 0.0))

    @staticmethod
    def record_mcp_tool(tool: str, status: str, latency_seconds: float, error_type: str | None = None) -> None:
        mcp_tool_calls.labels(tool=tool, status=status).inc()
        mcp_tool_latency.labels(tool=tool, status=status).observe(max(latency_seconds, 0.0))
        if error_type:
            mcp_tool_errors.labels(tool=tool, error_type=error_type).inc()

    @staticmethod
    def record_query_rewrite(strategy: str) -> None:
        query_rewrite_total.labels(strategy=strategy).inc()

    @staticmethod
    def record_low_relevance() -> None:
        low_relevance_total.inc()

    @staticmethod
    def record_langgraph_path(path: str) -> None:
        langgraph_path_total.labels(path=path).inc()

    @staticmethod
    def get_cache_hit_rate(cache_type: str) -> float:
        hits = cache_hit.labels(cache_type=cache_type)._value.get()
        misses = cache_miss.labels(cache_type=cache_type)._value.get()
        total = hits + misses
        return hits / total if total else 0.0
