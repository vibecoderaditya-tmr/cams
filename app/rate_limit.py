"""Lightweight sliding-window IP rate limiter for public registration endpoints."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        """Record a hit for `key` or raise 429 Too Many Requests."""
        if self.max_requests <= 0 or self.window_seconds <= 0:
            return

        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many registration attempts. Please wait a moment and try again.",
                )

            bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded hits (useful in tests)."""
        with self._lock:
            self._hits.clear()


def extract_client_ip(request: Request) -> str:
    """Extract client IP, honoring X-Forwarded-For behind Vercel/Coolify proxies."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        first_ip = forwarded_for.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
