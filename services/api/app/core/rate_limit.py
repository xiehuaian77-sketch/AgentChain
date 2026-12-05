import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings
from app.core.logging import request_id_ctx


@dataclass(frozen=True)
class RateLimitRule:
    bucket: str
    max_requests: int
    window_seconds: int = 60


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by (bucket, client_ip)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def check(self, bucket: str, client_key: str, max_requests: int, window_seconds: int = 60) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)

        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                return False, 0, retry_after

            dq.append(now)
            remaining = max(0, max_requests - len(dq))
            return True, remaining, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def resolve_rate_limit_rule(path: str, settings: Settings) -> RateLimitRule | None:
    """Map request path to its configured rate-limit bucket (None = exempt)."""
    if path in ("/api/health", "/api/v1/health", "/docs", "/redoc", "/openapi.json"):
        return None
    if path.startswith("/api/v1/auth/"):
        return RateLimitRule(bucket="auth", max_requests=settings.rate_limit_auth_per_minute)
    if path.startswith("/api/v1/chat/sessions/") and path.endswith("/messages"):
        return RateLimitRule(bucket="chat", max_requests=settings.rate_limit_chat_per_minute)
    if path.startswith("/api/v1/tx-drafts"):
        return RateLimitRule(bucket="tx_draft", max_requests=settings.rate_limit_tx_draft_per_minute)
    if path.startswith("/api/blockchain/") or path.startswith("/api/v1/blockchain/"):
        return RateLimitRule(bucket="blockchain", max_requests=settings.rate_limit_blockchain_per_minute)
    return RateLimitRule(bucket="default", max_requests=settings.rate_limit_default_per_minute)


def build_rate_limit_response(limit: int, retry_after: int) -> JSONResponse:
    req_id = request_id_ctx.get()
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={
            "Retry-After": str(retry_after),
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": "0",
            "X-Request-ID": req_id,
        },
        content={
            "request_id": req_id,
            "success": False,
            "data": None,
            "error": {
                "code": "RATE_LIMITED",
                "message": "请求过于频繁，触发 API 速率限制，请稍后重试。",
                "details": {"retry_after_seconds": retry_after, "limit_per_minute": limit},
            },
        },
    )


def extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
