import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import TooManyRequests

WINDOW_SECONDS = 60
MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    """Sliding-window limiter held in memory.

    Counts are per process. Move them to Redis before running several workers.
    """

    def __init__(self) -> None:
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        cutoff = now - WINDOW_SECONDS
        with self._lock:
            if len(self._hits) > MAX_TRACKED_CLIENTS:
                self._drop_idle(cutoff)
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                raise TooManyRequests("Too many attempts. Wait a minute and try again.")
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _drop_idle(self, cutoff: float) -> None:
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]


auth_limiter = RateLimiter()


def limit_auth_attempts(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    auth_limiter.check(f"{request.url.path}:{client}", get_settings().auth_attempts_per_minute)
