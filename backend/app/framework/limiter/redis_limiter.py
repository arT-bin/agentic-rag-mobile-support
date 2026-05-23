import time

import redis


class SlidingWindowLimiter:
    def __init__(self, redis_url: str, limit: int, window_seconds: int):
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.limit = limit
        self.window_seconds = window_seconds

    def allow(self, key: str) -> bool:
        now = time.time()
        bucket = f"limit:{key}"
        try:
            pipe = self.client.pipeline()
            pipe.zremrangebyscore(bucket, 0, now - self.window_seconds)
            pipe.zadd(bucket, {f"{now}:{time.perf_counter_ns()}": now})
            pipe.zcard(bucket)
            pipe.expire(bucket, self.window_seconds)
            _, _, count, _ = pipe.execute()
            return int(count) <= self.limit
        except Exception:
            return True
