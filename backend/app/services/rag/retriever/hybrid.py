import hashlib
import logging

from app.core.config import Settings
from app.framework.cache.redis_cache import RedisCache
from app.monitoring.metrics import MetricsCollector
from app.models.schemas import SearchResult
from app.services.embeddings import EmbeddingClient
from app.services.rag.retriever.bm25 import BM25Retriever
from app.services.rag.retriever.exact import ExactRetriever
from app.services.vector_store import QdrantVectorStore


class HybridRetriever:
    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingClient,
        vector_store: QdrantVectorStore,
    ):
        self.settings = settings
        self.embeddings = embeddings
        self.vector_store = vector_store
        self.bm25 = BM25Retriever(settings)
        self.exact = ExactRetriever(settings)
        self.cache = RedisCache(settings.redis_url)
        self.logger = logging.getLogger(__name__)

    async def search(self, query: str, limit: int = 20, strategy: str = "hybrid") -> list[SearchResult]:
        cache_key = self._cache_key(query, limit, strategy)
        cached = self.cache.get_json(cache_key)
        if cached:
            self.logger.info("query cache hit for retrieval")
            return [SearchResult(**item) for item in cached]

        vector_results: list[SearchResult] = []
        bm25_results: list[SearchResult] = []
        exact_results: list[SearchResult] = []

        if strategy in {"vector", "hybrid"}:
            query_vector = await self.embeddings.embed_query(query)
            vector_results = self.vector_store.search(query_vector, limit=limit)
            MetricsCollector.record_retrieval_results("vector", len(vector_results))
            for item in vector_results:
                item.metadata["retriever"] = "vector"

        if strategy in {"bm25", "hybrid"}:
            try:
                bm25_results = self.bm25.search(query, limit=limit)
                MetricsCollector.record_retrieval_results("bm25", len(bm25_results))
            except Exception:
                bm25_results = []
        if strategy == "hybrid":
            try:
                exact_results = self.exact.search(query, limit=limit)
                MetricsCollector.record_retrieval_results("exact", len(exact_results))
            except Exception:
                exact_results = []

        if strategy == "vector":
            results = vector_results[:limit]
            self._set_cache(cache_key, results)
            return results
        if strategy == "bm25":
            results = bm25_results[:limit]
            self._set_cache(cache_key, results)
            return results
        results = self._rrf(vector_results, bm25_results, exact_results, limit)
        MetricsCollector.record_retrieval_results("hybrid", len(results))
        self._set_cache(cache_key, results)
        return results

    def _cache_key(self, query: str, limit: int, strategy: str) -> str:
        digest = hashlib.sha256(f"{strategy}:{limit}:{query}".encode("utf-8")).hexdigest()
        return f"query:{digest}"

    def _set_cache(self, key: str, results: list[SearchResult]) -> None:
        self.cache.set_json(
            key,
            [item.model_dump() for item in results],
            self.settings.query_cache_ttl_seconds,
        )

    def _rrf(
        self,
        vector_results: list[SearchResult],
        bm25_results: list[SearchResult],
        exact_results: list[SearchResult],
        limit: int,
    ) -> list[SearchResult]:
        weights = {"vector": 0.7, "bm25": 0.3, "exact": 4.0}
        merged: dict[str, SearchResult] = {}
        scores: dict[str, float] = {}
        for channel, results in [
            ("vector", vector_results),
            ("bm25", bm25_results),
            ("exact", exact_results),
        ]:
            for rank, item in enumerate(results, start=1):
                merged.setdefault(item.chunk_id, item)
                scores[item.chunk_id] = scores.get(item.chunk_id, 0.0) + weights[channel] / (60 + rank)
        ranked = sorted(merged.values(), key=lambda item: scores.get(item.chunk_id, 0.0), reverse=True)
        return [
            item.model_copy(update={"score": scores.get(item.chunk_id, item.score)})
            for item in ranked[:limit]
        ]
