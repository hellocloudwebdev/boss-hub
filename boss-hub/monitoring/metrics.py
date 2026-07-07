"""Metrics collection - Prometheus-compatible counters, gauges, and histograms.

Provides:
- Request counts by endpoint and status code
- Response time histograms
- Active WebSocket connections
- Queue depth and throughput
- Memory usage tracking
"""

import time
import asyncio
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, field
from collections import defaultdict
import json


@dataclass
class Counter:
    """Monotonically increasing counter."""
    name: str
    help_text: str
    labels: Dict[str, str] = field(default_factory=dict)
    _value: float = 0.0
    
    def inc(self, amount: float = 1.0):
        self._value += amount
    
    def get(self) -> float:
        return self._value
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": "counter",
            "name": self.name,
            "help": self.help_text,
            "value": self._value,
            "labels": self.labels
        }


@dataclass
class Gauge:
    """Value that can go up or down."""
    name: str
    help_text: str
    labels: Dict[str, str] = field(default_factory=dict)
    _value: float = 0.0
    
    def set(self, value: float):
        self._value = value
    
    def inc(self, amount: float = 1.0):
        self._value += amount
    
    def dec(self, amount: float = 1.0):
        self._value -= amount
    
    def get(self) -> float:
        return self._value
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": "gauge",
            "name": self.name,
            "help": self.help_text,
            "value": self._value,
            "labels": self.labels
        }


@dataclass
class Histogram:
    """Distribution of values into buckets."""
    name: str
    help_text: str
    buckets: List[float] = field(default_factory=lambda: [10, 50, 100, 250, 500, 1000, 2500, 5000, 10000])
    labels: Dict[str, str] = field(default_factory=dict)
    _values: List[float] = field(default_factory=list)
    _sum: float = 0.0
    _count: int = 0
    
    def observe(self, value: float):
        self._values.append(value)
        self._sum += value
        self._count += 1
    
    def get(self) -> Dict[str, Any]:
        # Build bucket counts
        bucket_counts = {}
        for bucket in self.buckets:
            bucket_counts[str(bucket)] = sum(1 for v in self._values if v <= bucket)
        bucket_counts["+Inf"] = self._count
        
        return {
            "buckets": bucket_counts,
            "sum": self._sum,
            "count": self._count
        }
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": "histogram",
            "name": self.name,
            "help": self.help_text,
            **self.get(),
            "labels": self.labels
        }


class MetricsCollector:
    """Centralized metrics collection with Prometheus-compatible output.
    
    Metrics:
    - http_requests_total (counter) by method, endpoint, status
    - http_request_duration_seconds (histogram)
    - websocket_connections_active (gauge)
    - websocket_messages_total (counter)
    - job_queue_depth (gauge)
    - job_processing_duration_seconds (histogram)
    - llm_requests_total (counter) by provider
    - llm_request_duration_seconds (histogram)
    - memory_queries_total (counter) by layer
    - active_sandboxes (gauge)
    - system_uptime_seconds (gauge)
    """
    
    def __init__(self):
        self._counters: Dict[str, Counter] = {}
        self._gauges: Dict[str, Gauge] = {}
        self._histograms: Dict[str, Histogram] = {}
        self._start_time = time.time()
        self._lock = asyncio.Lock()
    
    def counter(self, name: str, help_text: str, labels: Optional[Dict[str, str]] = None) -> Counter:
        """Get or create a counter."""
        key = self._key(name, labels or {})
        if key not in self._counters:
            self._counters[key] = Counter(name, help_text, labels or {})
        return self._counters[key]
    
    def gauge(self, name: str, help_text: str, labels: Optional[Dict[str, str]] = None) -> Gauge:
        """Get or create a gauge."""
        key = self._key(name, labels or {})
        if key not in self._gauges:
            self._gauges[key] = Gauge(name, help_text, labels or {})
        return self._gauges[key]
    
    def histogram(self, name: str, help_text: str, labels: Optional[Dict[str, str]] = None) -> Histogram:
        """Get or create a histogram."""
        key = self._key(name, labels or {})
        if key not in self._histograms:
            self._histograms[key] = Histogram(name, help_text, labels=labels or {})
        return self._histograms[key]
    
    def _key(self, name: str, labels: Dict[str, str]) -> str:
        if not labels:
            return name
        label_str = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
        return f'{name}{{{label_str}}}'
    
    def record_http_request(self, method: str, endpoint: str, status_code: int, duration_ms: float):
        """Record an HTTP request metric."""
        labels = {"method": method, "endpoint": endpoint, "status": str(status_code)}
        self.counter("http_requests_total", "Total HTTP requests", labels).inc()
        self.histogram("http_request_duration_ms", "HTTP request duration in milliseconds").observe(duration_ms)
    
    def record_websocket_event(self, event_type: str):
        """Record WebSocket event."""
        self.counter("websocket_messages_total", "Total WebSocket messages", {"type": event_type}).inc()
    
    def record_llm_request(self, provider: str, duration_ms: float, success: bool = True):
        """Record LLM API call."""
        status = "success" if success else "error"
        self.counter("llm_requests_total", "Total LLM API requests", {"provider": provider, "status": status}).inc()
        self.histogram("llm_request_duration_ms", "LLM request duration in milliseconds", {"provider": provider}).observe(duration_ms)
    
    def record_memory_query(self, layer: str, duration_ms: float):
        """Record memory layer query."""
        self.counter("memory_queries_total", "Total memory queries", {"layer": layer}).inc()
        self.histogram("memory_query_duration_ms", "Memory query duration in milliseconds", {"layer": layer}).observe(duration_ms)
    
    def get_all(self) -> Dict[str, Any]:
        """Get all metrics as a dict."""
        # Uptime gauge
        uptime = Gauge("system_uptime_seconds", "System uptime in seconds")
        uptime.set(time.time() - self._start_time)
        
        return {
            "counters": {k: v.to_dict() for k, v in self._counters.items()},
            "gauges": {k: v.to_dict() for k, v in self._gauges.items()},
            "histograms": {k: v.to_dict() for k, v in self._histograms.items()},
            "uptime": uptime.to_dict(),
            "timestamp": time.time()
        }
    
    def to_prometheus(self) -> str:
        """Export metrics in Prometheus text format.
        
        Example output:
        # HELP http_requests_total Total HTTP requests
        # TYPE http_requests_total counter
        http_requests_total{method="GET",endpoint="/health",status="200"} 42
        """
        lines = []
        
        for counter in self._counters.values():
            lines.append(f"# HELP {counter.name} {counter.help_text}")
            lines.append(f"# TYPE {counter.name} counter")
            label_str = ",".join(f'{k}="{v}"' for k, v in counter.labels.items()) if counter.labels else ""
            if label_str:
                lines.append(f'{counter.name}{{{label_str}}} {counter._value}')
            else:
                lines.append(f'{counter.name} {counter._value}')
        
        for gauge in self._gauges.values():
            lines.append(f"# HELP {gauge.name} {gauge.help_text}")
            lines.append(f"# TYPE {gauge.name} gauge")
            label_str = ",".join(f'{k}="{v}"' for k, v in gauge.labels.items()) if gauge.labels else ""
            if label_str:
                lines.append(f'{gauge.name}{{{label_str}}} {gauge._value}')
            else:
                lines.append(f'{gauge.name} {gauge._value}')
        
        # Uptime
        uptime = time.time() - self._start_time
        lines.append("# HELP system_uptime_seconds System uptime in seconds")
        lines.append("# TYPE system_uptime_seconds gauge")
        lines.append(f"system_uptime_seconds {uptime}")
        
        return "\n".join(lines) + "\n"


# Global metrics instance
metrics = MetricsCollector()
