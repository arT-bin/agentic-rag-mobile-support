import time

from fastapi import Request

from app.monitoring.metrics import MetricsCollector, active_requests


async def metrics_middleware(request: Request, call_next):
    endpoint = request.url.path
    method = request.method
    active_requests.labels(endpoint=endpoint).inc()
    started = time.time()
    try:
        response = await call_next(request)
        MetricsCollector.record_request(endpoint, method, response.status_code, time.time() - started)
        return response
    except Exception as exc:
        MetricsCollector.record_error(endpoint, type(exc).__name__)
        raise
    finally:
        active_requests.labels(endpoint=endpoint).dec()
