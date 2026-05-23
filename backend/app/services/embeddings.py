import hashlib
import logging
import math
import re

import httpx

from app.core.config import Settings
from app.framework.cache.redis_cache import RedisCache
from app.infra_ai.llm.circuit_breaker import CircuitOpenError, get_model_breaker


logger = logging.getLogger(__name__)


class EmbeddingClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache = RedisCache(settings.redis_url)
        self.breaker = get_model_breaker(
            f"embedding:{settings.embedding_model}",
            settings.circuit_failure_rate_threshold,
            settings.circuit_window_seconds,
            settings.circuit_open_seconds,
        )

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.settings.dashscope_api_key:
            try:
                return await self._embed_with_dashscope(texts)
            except CircuitOpenError:
                logger.warning("embedding circuit open; using deterministic fallback")
                return [self._deterministic_embedding(text) for text in texts]
            except Exception:
                # Keep the MVP usable during local development even when the remote model fails.
                return [self._deterministic_embedding(text) for text in texts]
        return [self._deterministic_embedding(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        cache_key = (
            f"embedding:{self.settings.embedding_model}:{self.settings.embedding_dimensions}:"
            f"{hashlib.sha256(text.encode('utf-8')).hexdigest()}"
        )
        cached = self.cache.get_json(cache_key)
        if cached:
            logger.info("embedding cache hit for query")
            return [float(value) for value in cached]
        vector = (await self.embed_texts([text]))[0]
        self.cache.set_json(cache_key, vector, self.settings.embedding_cache_ttl_seconds)
        return vector

    async def _embed_with_dashscope(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.settings.dashscope_base_url.rstrip('/')}/embeddings"
        payload = {
            "model": self.settings.embedding_model,
            "input": texts if len(texts) > 1 else texts[0],
            "dimensions": self.settings.embedding_dimensions,
        }
        self.breaker.before_call()
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                response = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {self.settings.dashscope_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()["data"]
                data = sorted(data, key=lambda item: item.get("index", 0))
                self.breaker.record_success()
                return [item["embedding"] for item in data]
            except Exception:
                self.breaker.record_failure()
                raise

    def _deterministic_embedding(self, text: str) -> list[float]:
        dimensions = self.settings.embedding_dimensions
        vector = [0.0] * dimensions
        tokens = re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", text.lower())
        if not tokens:
            tokens = [text]

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign

        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]
