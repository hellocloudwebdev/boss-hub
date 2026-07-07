"""Rate limiting middleware using token bucket algorithm."""

import time
import json
import logging
from collections import defaultdict
from typing import Dict, Optional
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from dataclasses import dataclass, field


logger = logging.getLogger("boss_hub.rate_limit")


@dataclass
class TokenBucket:
    """Token bucket for rate limiting.
    
    Args:
        capacity: Maximum tokens in bucket
        refill_rate: Tokens added per second
    """
    capacity: int
    refill_rate: float
    tokens: float = field(default=0, init=False)
    last_refill: float = field(default_factory=time.time, init=False)
    
    def _refill(self):
        now = time.time()
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.last_refill = now
    
    def consume(self, tokens: int = 1) -> bool:
        """Try to consume tokens. Returns True if allowed."""
        self._refill()
        if self.tokens >= tokens:
            self.tokens -= tokens
            return True
        return False
    
    def retry_after(self) -> int:
        """Seconds until next token available."""
        self._refill()
        if self.tokens >= 1:
            return 0
        return int((1 - self.tokens) / self.refill_rate) + 1


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Token bucket rate limiting per client IP.
    
    Configurable per-endpoint limits. Default: 60 requests/minute.
    """
    
    def __init__(
        self,
        app,
        default_capacity: int = 60,
        default_refill: float = 1.0,  # 1 per second = 60/min
        endpoint_limits: Optional[Dict[str, tuple]] = None,
        exclude_paths: Optional[list] = None
    ):
        """
        Args:
            endpoint_limits: Dict mapping path prefix to (capacity, refill_rate)
                e.g. {"/api/chat": (10, 0.5)} = 10 tokens, 0.5/sec = 30/min
        """
        super().__init__(app)
        self.default_capacity = default_capacity
        self.default_refill = default_refill
        self.endpoint_limits = endpoint_limits or {}
        self.exclude_paths = set(exclude_paths or ["/health", "/metrics", "/static/", "/favicon.ico", "/docs", "/openapi.json"])
        self._buckets: Dict[str, TokenBucket] = {}
    
    def _get_bucket(self, client_id: str, path: str) -> TokenBucket:
        """Get or create token bucket for this client+endpoint."""
        # Check for endpoint-specific limits
        for prefix, (cap, rate) in self.endpoint_limits.items():
            if path.startswith(prefix):
                key = f"{client_id}:{prefix}"
                if key not in self._buckets:
                    self._buckets[key] = TokenBucket(capacity=cap, refill_rate=rate)
                return self._buckets[key]
        
        # Default bucket
        key = f"{client_id}:default"
        if key not in self._buckets:
            self._buckets[key] = TokenBucket(
                capacity=self.default_capacity,
                refill_rate=self.default_refill
            )
        return self._buckets[key]
    
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        
        # Skip excluded paths
        if any(path.startswith(p.rstrip("/")) for p in self.exclude_paths):
            return await call_next(request)
        
        # Use API key as identifier if present, else IP
        client_id = request.headers.get("X-API-Key", "")
        if not client_id and request.client:
            client_id = request.client.host
        if not client_id:
            client_id = "anonymous"
        
        bucket = self._get_bucket(client_id, path)
        
        if not bucket.consume():
            retry_after = bucket.retry_after()
            logger.warning(f"Rate limit exceeded for {client_id} on {path}")
            return Response(
                content=json.dumps({
                    "detail": "Rate limit exceeded",
                    "retry_after_seconds": retry_after
                }),
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                media_type="application/json"
            )
        
        response = await call_next(request)
        
        # Add rate limit headers
        bucket._refill()
        response.headers["X-RateLimit-Remaining"] = str(int(bucket.tokens))
        response.headers["X-RateLimit-Limit"] = str(bucket.capacity)
        
        return response


import json
