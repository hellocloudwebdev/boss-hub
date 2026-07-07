"""Tests for middleware: tracing, auth, rate limiting."""

import pytest
import asyncio
import time
from unittest.mock import MagicMock, AsyncMock
from starlette.requests import Request
from starlette.responses import Response
from starlette.testclient import TestClient

from middleware.tracing import RequestTracingMiddleware
from middleware.auth import APIKeyAuthMiddleware, get_api_key, _get_valid_keys
from middleware.rate_limit import RateLimitMiddleware, TokenBucket


class TestTokenBucket:
    """Test token bucket algorithm."""
    
    def test_basic_consumption(self):
        bucket = TokenBucket(capacity=10, refill_rate=1.0)
        # Initially empty, so should fail without refill
        bucket.tokens = 5  # Manually set for test
        bucket.last_refill = time.time()
        
        assert bucket.consume()
        assert bucket.tokens == 4
    
    def test_empty_bucket(self):
        bucket = TokenBucket(capacity=1, refill_rate=0.1)
        bucket.tokens = 0
        bucket.last_refill = time.time()
        
        assert not bucket.consume()
    
    def test_refill(self):
        bucket = TokenBucket(capacity=10, refill_rate=1.0)
        bucket.tokens = 0
        bucket.last_refill = time.time() - 5  # 5 seconds ago
        
        # Should have refilled 5 tokens
        assert bucket.consume()
        assert bucket.consume()
        assert bucket.consume()
        assert bucket.consume()
        assert bucket.consume()
        # 6th should fail
        assert not bucket.consume()
    
    def test_retry_after(self):
        bucket = TokenBucket(capacity=1, refill_rate=0.5)
        bucket.tokens = 0
        bucket.last_refill = time.time()
        
        retry = bucket.retry_after()
        assert retry > 0
    
    def test_capacity_limit(self):
        bucket = TokenBucket(capacity=2, refill_rate=10.0)
        bucket.tokens = 0
        bucket.last_refill = time.time() - 10  # Should cap at capacity
        
        bucket._refill()
        assert bucket.tokens == 2  # Not 100


class TestRateLimitMiddleware:
    """Test rate limiting middleware."""
    
    @pytest.mark.asyncio
    async def test_rate_limit_allows_requests(self):
        from starlette.applications import Starlette
        
        async def app(scope, receive, send):
            response = Response("OK", status_code=200)
            await response(scope, receive, send)
        
        middleware = RateLimitMiddleware(app, default_capacity=100)
        
        # Create mock request
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/test",
            "headers": [],
        }
        
        # Should allow
        response = await middleware.dispatch(Request(scope, None, None), app)
        assert response.status_code == 200
    
    def test_different_buckets_per_endpoint(self):
        middleware = RateLimitMiddleware(
            MagicMock(),
            default_capacity=60,
            endpoint_limits={"/api/chat": (10, 0.5)}
        )
        
        bucket1 = middleware._get_bucket("client1", "/api/chat")
        bucket2 = middleware._get_bucket("client1", "/api/other")
        
        assert bucket1.capacity == 10
        assert bucket2.capacity == 60


class TestAuthMiddleware:
    """Test API key authentication."""
    
    def test_get_valid_keys_empty(self, monkeypatch):
        monkeypatch.delenv("BOSS_API_KEY", raising=False)
        monkeypatch.delenv("BOSS_API_KEYS", raising=False)
        keys = _get_valid_keys()
        assert len(keys) == 0
    
    def test_get_valid_keys_single(self, monkeypatch):
        monkeypatch.setenv("BOSS_API_KEY", "test_key_123")
        keys = _get_valid_keys()
        assert "test_key_123" in keys
    
    def test_get_valid_keys_multiple(self, monkeypatch):
        monkeypatch.setenv("BOSS_API_KEYS", "key1,key2, key3")
        keys = _get_valid_keys()
        assert "key1" in keys
        assert "key2" in keys
        assert "key3" in keys


class TestRequestTracing:
    """Test request tracing middleware."""
    
    @pytest.mark.asyncio
    async def test_adds_request_id_header(self):
        from starlette.applications import Starlette
        
        async def app(scope, receive, send):
            response = Response("OK", status_code=200)
            await response(scope, receive, send)
        
        middleware = RequestTracingMiddleware(app)
        
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/test",
            "headers": [],
            "client": ("127.0.0.1", 1234),
        }
        
        response = await middleware.dispatch(Request(scope, None, None), app)
        assert "X-Request-ID" in response.headers
        assert "X-Response-Time" in response.headers
    
    @pytest.mark.asyncio
    async def test_preserves_existing_request_id(self):
        from starlette.applications import Starlette
        
        async def app(scope, receive, send):
            response = Response("OK", status_code=200)
            await response(scope, receive, send)
        
        middleware = RequestTracingMiddleware(app)
        
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/test",
            "headers": [(b"x-request-id", b"existing-id-123")],
            "client": ("127.0.0.1", 1234),
        }
        
        response = await middleware.dispatch(Request(scope, None, None), app)
        assert response.headers["X-Request-ID"] == "existing-id-123"
    
    @pytest.mark.asyncio
    async def test_excludes_health_path(self):
        from starlette.applications import Starlette
        
        async def app(scope, receive, send):
            response = Response("OK", status_code=200)
            await response(scope, receive, send)
        
        middleware = RequestTracingMiddleware(app, exclude_paths=["/health"])
        
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/health",
            "headers": [],
            "client": ("127.0.0.1", 1234),
        }
        
        response = await middleware.dispatch(Request(scope, None, None), app)
        # Should still add headers but not log
        assert "X-Request-ID" in response.headers
