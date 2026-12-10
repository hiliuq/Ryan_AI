import asyncio
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import HTTPException, status


class SlidingWindowRateLimiter:
    """In-memory per-key sliding window rate limiter (60-second window)."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check_and_consume(self, key: str, limit_per_minute: int) -> None:
        if limit_per_minute <= 0:
            return
        now = time.monotonic()
        cutoff = now - 60.0
        async with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit_per_minute:
                retry_after = max(1, int(60 - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "code": "rate_limit_exceeded",
                        "message": f"Vượt quá giới hạn {limit_per_minute} yêu cầu/phút. Vui lòng thử lại sau {retry_after}s.",
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    async def reset(self) -> None:
        async with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()
