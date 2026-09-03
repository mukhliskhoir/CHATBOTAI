import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, status

from app.core.config import settings


class InMemoryRateLimiter:
    """
    Rate limiter in-memory.

    Cocok untuk localhost/pilot satu instance.
    Untuk deployment multi-server, ganti dengan Redis atau API Gateway.
    """

    def __init__(self) -> None:
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, client_key: str) -> None:
        now = time.monotonic()
        window = settings.chat_rate_limit_window_seconds
        maximum = settings.chat_rate_limit_requests

        with self._lock:
            timestamps = self._requests[client_key]

            while timestamps and now - timestamps[0] >= window:
                timestamps.popleft()

            if len(timestamps) >= maximum:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        "Terlalu banyak permintaan. "
                        "Silakan tunggu sebentar sebelum mengirim pesan lagi."
                    ),
                )

            timestamps.append(now)


rate_limiter = InMemoryRateLimiter()
