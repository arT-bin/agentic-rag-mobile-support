from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import Settings
from app.framework.limiter.redis_limiter import SlidingWindowLimiter


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: Settings):
        super().__init__(app)
        self.ip_limiter = SlidingWindowLimiter(settings.redis_url, settings.rate_limit_ip_per_minute, 60)
        self.user_limiter = SlidingWindowLimiter(settings.redis_url, settings.rate_limit_user_per_minute, 60)
        self.global_limiter = SlidingWindowLimiter(settings.redis_url, settings.rate_limit_global_per_minute, 60)

    async def dispatch(self, request: Request, call_next):
        if request.url.path.endswith("/health") or request.url.path.startswith("/metrics"):
            return await call_next(request)

        client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = client_ip or (request.client.host if request.client else "unknown")
        user_id = request.headers.get("x-user-id") or request.headers.get("x-session-id") or "anonymous"

        checks = [
            (self.global_limiter, "global"),
            (self.ip_limiter, f"ip:{client_ip}"),
            (self.user_limiter, f"user:{user_id}"),
        ]
        for limiter, key in checks:
            if not limiter.allow(key):
                return JSONResponse(
                    status_code=429,
                    content={"success": False, "code": "RATE_LIMITED", "message": "请求过于频繁，请稍后再试"},
                )
        return await call_next(request)
