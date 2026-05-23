from app.infra_ai.rerank.client import RerankClient
from app.models.schemas import SearchResult


class RetrievalPostProcessor:
    def __init__(self, reranker: RerankClient):
        self.reranker = reranker

    async def run(
        self,
        query: str,
        results: list[SearchResult],
        top_k: int = 5,
        min_score: float = 0.0,
    ) -> list[SearchResult]:
        deduped = self._dedup(results)
        filtered = [item for item in deduped if item.score >= min_score]
        reranked = await self.reranker.rerank(query, filtered, top_k=top_k)
        return reranked[:top_k]

    def _dedup(self, results: list[SearchResult]) -> list[SearchResult]:
        seen: set[str] = set()
        deduped: list[SearchResult] = []
        for item in results:
            if item.chunk_id in seen:
                continue
            seen.add(item.chunk_id)
            deduped.append(item)
        return deduped
