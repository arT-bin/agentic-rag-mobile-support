import json
from typing import Any

import redis

from app.monitoring.metrics import MetricsCollector


class RedisCache:
    def __init__(self, redis_url: str):
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)

    def get_json(self, key: str) -> Any | None:
        cache_type = key.split(":", 1)[0]
        try:
            value = self.client.get(key)
        except Exception:
            MetricsCollector.record_cache_miss(cache_type)
            return None
        if value is None:
            MetricsCollector.record_cache_miss(cache_type)
            return None
        try:
            MetricsCollector.record_cache_hit(cache_type)
            return json.loads(value)
        except json.JSONDecodeError:
            MetricsCollector.record_cache_miss(cache_type)
            return None

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            self.client.setex(key, ttl_seconds, json.dumps(value, ensure_ascii=False))
        except Exception:
            return
