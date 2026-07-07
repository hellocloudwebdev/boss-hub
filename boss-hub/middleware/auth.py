"""API Key authentication middleware for admin endpoints."""

import os
import secrets
import logging
from fastapi import Request, HTTPException, Security
from fastapi.security import APIKeyHeader
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from typing import Optional, List, Set


logger = logging.getLogger("boss_hub.auth")

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_api_key(request: Request = Security(api_key_header)) -> str:
    """Dependency to validate API key on protected endpoints.
    
    Usage:
        @router.post("/admin/action", dependencies=[Depends(get_api_key)])
    """
    if not request:
        raise HTTPException(status_code=401, detail="API key required")
    
    api_key = request.headers.get("X-API-Key")
    if not api_key:
        raise HTTPException(status_code=401, detail="API key required")
    
    valid_keys = _get_valid_keys()
    
    if api_key not in valid_keys:
        logger.warning(f"Invalid API key attempt from {request.client.host}")
        raise HTTPException(status_code=403, detail="Invalid API key")
    
    return api_key


def _get_valid_keys() -> Set[str]:
    """Get valid API keys from environment."""
    keys = set()
    
    # Primary key
    primary = os.getenv("BOSS_API_KEY")
    if primary:
        keys.add(primary)
    
    # Secondary keys (comma-separated)
    secondary = os.getenv("BOSS_API_KEYS", "")
    if secondary:
        keys.update(k.strip() for k in secondary.split(",") if k.strip())
    
    return keys


def generate_api_key() -> str:
    """Generate a secure random API key."""
    return "bh_" + secrets.token_urlsafe(32)


class APIKeyAuthMiddleware(BaseHTTPMiddleware):
    """Middleware that protects specific paths with API key authentication.
    
    Paths starting with any of the protected prefixes require a valid API key.
    """
    
    def __init__(
        self,
        app,
        protected_prefixes: Optional[List[str]] = None,
        exclude_paths: Optional[List[str]] = None
    ):
        super().__init__(app)
        self.protected_prefixes = protected_prefixes or ["/admin/", "/v1/"]
        self.exclude_paths = set(exclude_paths or ["/health", "/docs", "/openapi.json", "/ws", "/", "/chat", "/dashboard"])
        self.valid_keys = _get_valid_keys()
    
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        
        # Skip excluded paths
        if path in self.exclude_paths or path.startswith("/static/"):
            return await call_next(request)
        
        # Check if path is protected
        is_protected = any(path.startswith(prefix) for prefix in self.protected_prefixes)
        
        if is_protected:
            api_key = request.headers.get("X-API-Key")
            
            if not api_key:
                return Response(
                    content='{"detail": "API key required"}',
                    status_code=401,
                    media_type="application/json"
                )
            
            if api_key not in self.valid_keys:
                client_ip = request.client.host if request.client else "unknown"
                logger.warning(f"Invalid API key attempt on {path} from {client_ip}")
                return Response(
                    content='{"detail": "Invalid API key"}',
                    status_code=403,
                    media_type="application/json"
                )
        
        return await call_next(request)


