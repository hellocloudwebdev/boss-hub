"""Structured logging configuration with JSON output and request tracing."""

import json
import logging
import sys
import uuid
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from logging.handlers import RotatingFileHandler


class JSONLogFormatter(logging.Formatter):
    """Custom JSON formatter for structured logging.
    
    Output format:
    {
        "timestamp": "2026-05-06T00:00:00Z",
        "level": "INFO",
        "logger": "boss_hub",
        "message": "...",
        "correlation_id": "uuid",
        "duration_ms": 45.2,
        "extra": {...}
    }
    """
    
    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        
        # Add correlation ID if present
        if hasattr(record, "correlation_id"):
            log_entry["correlation_id"] = record.correlation_id
        
        # Add duration if present
        if hasattr(record, "duration_ms"):
            log_entry["duration_ms"] = record.duration_ms
        
        # Add extra fields
        if hasattr(record, "extra"):
            log_entry.update(record.extra)
        
        # Add exception info
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        
        # Add any custom attributes
        for key in ["request_id", "user_id", "endpoint", "method", "status_code", "client_ip"]:
            if hasattr(record, key):
                log_entry[key] = getattr(record, key)
        
        return json.dumps(log_entry, default=str)


def setup_logging(
    log_level: str = "INFO",
    log_dir: Optional[str] = None,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    backup_count: int = 5,
    enable_console: bool = True
) -> None:
    """Configure structured JSON logging with rotation.
    
    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR)
        log_dir: Directory for log files (None for no file logging)
        max_bytes: Max log file size before rotation
        backup_count: Number of backup files to keep
        enable_console: Whether to log to stdout
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper()))
    
    # Clear existing handlers
    root_logger.handlers = []
    
    formatter = JSONLogFormatter()
    
    # Console handler
    if enable_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        root_logger.addHandler(console_handler)
    
    # File handler with rotation
    if log_dir:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        
        file_handler = RotatingFileHandler(
            log_path / "boss_hub.log",
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    
    # Reduce noise from external libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


class LogContext:
    """Context manager for adding correlation ID and extra fields to logs.
    
    Usage:
        with LogContext(correlation_id="abc", user_id="123"):
            logger.info("Processing request")
    """
    
    def __init__(self, **kwargs):
        self.extra = kwargs
        self.correlation_id = kwargs.get("correlation_id", str(uuid.uuid4())[:8])
    
    def __enter__(self):
        logging.LoggerAdapter(
            logging.getLogger(),
            {"correlation_id": self.correlation_id, **self.extra}
        )
        return self
    
    def __exit__(self, *args):
        pass


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance."""
    return logging.getLogger(name)
