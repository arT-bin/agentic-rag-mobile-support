import json
from typing import Any

import redis


class RedisQueue:
    def __init__(self, redis_url: str, name: str):
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.name = f"queue:{name}"

    def push(self, payload: dict[str, Any]) -> None:
        self.client.rpush(self.name, json.dumps(payload, ensure_ascii=False))

    def pop(self, timeout_seconds: int = 1) -> dict[str, Any] | None:
        item = self.client.blpop(self.name, timeout=timeout_seconds)
        if not item:
            return None
        return json.loads(item[1])
