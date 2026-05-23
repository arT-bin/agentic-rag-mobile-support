import re

import httpx

from app.core.config import Settings
from app.monitoring.metrics import MetricsCollector
from app.models.schemas import SearchResult


class RerankClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = "qwen3-rerank"

    async def rerank(self, query: str, results: list[SearchResult], top_k: int = 5) -> list[SearchResult]:
        if not results:
            return []
        if self.settings.enable_remote_rerank and self.settings.dashscope_api_key:
            try:
                return await self._rerank_dashscope(query, results, top_k)
            except Exception:
                pass
        return self._fallback_rerank(query, results, top_k)

    async def _rerank_dashscope(
        self,
        query: str,
        results: list[SearchResult],
        top_k: int,
    ) -> list[SearchResult]:
        url = f"{self.settings.dashscope_base_url.rstrip('/')}/rerank"
        payload = {
            "model": self.model,
            "query": query,
            "documents": [item.text for item in results],
            "top_n": min(top_k, len(results)),
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {self.settings.dashscope_api_key}"},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
        ranked = []
        for item in data.get("results", []):
            original = results[item["index"]]
            ranked.append(original.model_copy(update={"score": float(item.get("relevance_score", original.score))}))
        return ranked[:top_k]

    def _fallback_rerank(self, query: str, results: list[SearchResult], top_k: int) -> list[SearchResult]:
        query_tokens = set(re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", query.lower()))
        domain_terms = [
            "发热",
            "充电",
            "快充",
            "耗电",
            "黑屏",
            "开机",
            "卡顿",
            "闪退",
            "信号",
            "屏幕",
            "相机",
            "麦克风",
            "保修",
            "寄修",
            "服务中心",
        ]
        query_terms = [term for term in domain_terms if term in query]

        def score(item: SearchResult) -> float:
            text_tokens = set(re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", f"{item.title} {item.text}".lower()))
            overlap = len(query_tokens & text_tokens) / max(len(query_tokens), 1)
            term_boost = 0.0
            for term in query_terms:
                if term in item.title:
                    term_boost += 10.0
                elif term in item.text:
                    term_boost += 2.0
            generic_penalty = 3.0 if item.title in {"荣耀手机支持", "荣耀平板支持", "荣耀笔记本支持"} else 0.0
            return item.score + overlap + term_boost - generic_penalty

        ranked = []
        for item in sorted(results, key=score, reverse=True)[:top_k]:
            normalized = max(0.0, min(score(item) / 10.0, 1.0))
            MetricsCollector.record_rerank_score(normalized)
            ranked.append(item.model_copy(update={"score": normalized}))
        return ranked
