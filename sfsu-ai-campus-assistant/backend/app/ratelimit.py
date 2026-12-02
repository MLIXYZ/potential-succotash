"""Small in-memory sliding-window rate limiter.

In memory is enough here: the service runs a single Uvicorn worker (see
deploy/campus-assistant.service), so every request passes through this process.
Limits reset on restart, which is acceptable for throttling.

Limits are set as "COUNT/SECONDS" strings, e.g. CHAT_RATE_LIMIT=20/60.
"""

import math
import os
import threading
import time
from collections import deque

from fastapi import HTTPException


def _parse(spec: str) -> tuple[int, float]:
    count, _, seconds = spec.partition("/")
    return int(count), float(seconds)


class RateLimiter:
    def __init__(self, env_var: str, default: str) -> None:
        self._env_var = env_var
        self._default = default
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def _limits(self) -> tuple[int, float]:
        # Read at call time so tests and .env changes take effect without re-import.
        return _parse(os.getenv(self._env_var, self._default))

    def hit(self, key: str) -> None:
        """Record one request for key, or raise 429 if key is over its limit."""
        limit, window = self._limits()
        if limit <= 0:
            return  # "0/60" disables the limit
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = math.ceil(hits[0] + window - now)
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please wait a moment and try again.",
                    headers={"Retry-After": str(max(retry_after, 1))},
                )
            hits.append(now)
            # Drop idle keys now and then so the dict can't grow without bound.
            if len(self._hits) > 10_000:
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - window}

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Login is throttled per client IP and per email, which slows both password
# guessing against one account and spraying one password across many.
login_limiter = RateLimiter("LOGIN_RATE_LIMIT", "10/300")
# Chat is throttled per signed-in user: each request costs a Claude call.
chat_limiter = RateLimiter("CHAT_RATE_LIMIT", "20/60")
