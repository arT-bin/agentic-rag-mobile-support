import time
from collections import deque


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    def __init__(
        self,
        failure_rate_threshold: float = 0.5,
        window_seconds: int = 10,
        open_seconds: int = 30,
        min_calls: int = 4,
    ):
        self.failure_rate_threshold = failure_rate_threshold
        self.window_seconds = window_seconds
        self.open_seconds = open_seconds
        self.min_calls = min_calls
        self.events: deque[tuple[float, bool]] = deque()
        self.opened_at: float | None = None

    def allow(self) -> bool:
        now = time.time()
        if self.opened_at is None:
            return True
        if now - self.opened_at >= self.open_seconds:
            self.opened_at = None
            self.events.clear()
            return True
        return False

    def before_call(self) -> None:
        if not self.allow():
            raise CircuitOpenError("model circuit is open")

    def record_success(self) -> None:
        self._record(True)

    def record_failure(self) -> None:
        self._record(False)

    def _record(self, ok: bool) -> None:
        now = time.time()
        self.events.append((now, ok))
        while self.events and now - self.events[0][0] > self.window_seconds:
            self.events.popleft()
        if len(self.events) < self.min_calls:
            return
        failures = sum(1 for _, success in self.events if not success)
        if failures / len(self.events) >= self.failure_rate_threshold:
            self.opened_at = now


_breakers: dict[str, CircuitBreaker] = {}


def get_model_breaker(name: str, failure_rate: float, window_seconds: int, open_seconds: int) -> CircuitBreaker:
    if name not in _breakers:
        _breakers[name] = CircuitBreaker(
            failure_rate_threshold=failure_rate,
            window_seconds=window_seconds,
            open_seconds=open_seconds,
        )
    return _breakers[name]
