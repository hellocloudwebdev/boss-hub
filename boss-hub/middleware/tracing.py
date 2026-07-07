"""Request tracing middleware - adds correlation IDs and logs request/response."""

import time
import uuid
import logging
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from typing import Optional
from monitoring.metrics import metrics


class RequestTracingMiddleware(BaseHTTPMiddleware):
    """Middleware that adds correlation IDs to all requests and logs timing.
    
    Adds:
    - X-Request-ID header (generated or from client)
    - Request timing (duration_ms in logs)
    - Structured logging for every request
    """
    
    def __init__(
        self,
        app,
        exclude_paths: Optional[list] = None,
        log_body: bool = False
    ):
        super().__init__(app)
        self.exclude_paths = set(exclude_paths or ["/health", "/metrics", "/static/", "/favicon.ico"])
        self.log_body = log_body
        self.logger = logging.getLogger("boss_hub.requests")
    
    async def dispatch(self, request: Request, call_next) -> Response:
        # Extract or generate correlation ID
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:16])
        request.state.request_id = request_id
        request.state.start_time = time.time()
        
        # Skip excluded paths
        path = request.url.path
        should_log = not any(path.startswith(p.rstrip("/")) for p in self.exclude_paths)
        
        if should_log:
            self.logger.info(
                f"Request started: {request.method} {path}",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "endpoint": path,
                    "client_ip": request.client.host if request.client else None,
                    "user_agent": request.headers.get("user-agent", ""),
                }
            )
        
        response = await call_next(request)
        
        # Calculate duration
        duration_ms = (time.time() - request.state.start_time) * 1000
        
        # Add correlation ID to response
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{duration_ms:.2f}ms"
        
        # Record metrics
        metrics.record_http_request(
            method=request.method,
            endpoint=path,
            status_code=response.status_code,
            duration_ms=duration_ms
        )
        
        if should_log:
            extra = {
                "request_id": request_id,
                "method": request.method,
                "endpoint": path,
                "status_code": response.status_code,
                "duration_ms": round(duration_ms, 2),
                "client_ip": request.client.host if request.client else None,
            }
            
            # Log at appropriate level based on status
            if response.status_code >= 500:
                self.logger.error(
                    f"Request failed: {request.method} {path} -> {response.status_code} in {duration_ms:.1f}ms",
                    extra=extra
                )
            elif response.status_code >= 400:
                self.logger.warning(
                    f"Request error: {request.method} {path} -> {response.status_code} in {duration_ms:.1f}ms",
                    extra=extra
                )
            else:
                self.logger.info(
                    f"Request completed: {request.method} {path} -> {response.status_code} in {duration_ms:.1f}ms",
                    extra=extra
                )
        
        return response
