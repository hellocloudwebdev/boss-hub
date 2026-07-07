"""Tests for monitoring modules: metrics and health."""

import pytest
import time
import asyncio
from monitoring.metrics import MetricsCollector, Counter, Gauge, Histogram
from monitoring.health import HealthMonitor, HealthStatus, ComponentHealth


class TestMetricsCollector:
    """Test metrics collection."""
    
    @pytest.fixture
    def metrics(self):
        return MetricsCollector()
    
    def test_counter_creation(self, metrics):
        counter = metrics.counter("test_counter", "A test counter")
        assert counter._value == 0
        counter.inc()
        assert counter._value == 1
        counter.inc(5)
        assert counter._value == 6
    
    def test_gauge_creation(self, metrics):
        gauge = metrics.gauge("test_gauge", "A test gauge")
        gauge.set(42)
        assert gauge._value == 42
        gauge.inc(8)
        assert gauge._value == 50
        gauge.dec(10)
        assert gauge._value == 40
    
    def test_histogram_creation(self, metrics):
        hist = metrics.histogram("test_hist", "A test histogram")
        hist.observe(50)
        hist.observe(150)
        hist.observe(250)
        
        result = hist.get()
        assert result["count"] == 3
        assert result["sum"] == 450
        assert result["buckets"]["100"] == 1
        assert result["buckets"]["250"] == 3
        assert result["buckets"]["+Inf"] == 3
    
    def test_record_http_request(self, metrics):
        metrics.record_http_request("GET", "/health", 200, 45.0)
        metrics.record_http_request("GET", "/health", 200, 55.0)
        
        all_metrics = metrics.get_all()
        counters = all_metrics["counters"]
        assert any("http_requests_total" in k for k in counters)
        histograms = all_metrics["histograms"]
        assert any("http_request_duration_ms" in k for k in histograms)
    
    def test_prometheus_format(self, metrics):
        metrics.counter("requests_total", "Total requests").inc(5)
        metrics.gauge("active_connections", "Active connections").set(3)
        
        output = metrics.to_prometheus()
        assert "# HELP requests_total Total requests" in output
        assert "# TYPE requests_total counter" in output
        assert "requests_total 5" in output
        assert "# TYPE active_connections gauge" in output
        assert "active_connections 3" in output
        assert "# HELP system_uptime_seconds" in output
    
    def test_counter_with_labels(self, metrics):
        c1 = metrics.counter("req", "Requests", {"method": "GET"})
        c2 = metrics.counter("req", "Requests", {"method": "POST"})
        c1.inc()
        c2.inc(2)
        
        assert c1._value == 1
        assert c2._value == 2
    
    def test_histogram_percentiles(self, metrics):
        hist = metrics.histogram("latency", "Request latency")
        for i in range(100):
            hist.observe(i * 10)  # 0 to 990
        
        result = hist.get()
        assert result["count"] == 100
        assert result["sum"] == 49500  # sum of 0,10,20,...,990


class TestHealthMonitor:
    """Test health monitoring."""
    
    @pytest.fixture
    def mock_app_state(self):
        from unittest.mock import MagicMock, AsyncMock
        
        state = MagicMock()
        state.temporal_memory = MagicMock()
        state.temporal_memory.health = AsyncMock(return_value={"status": "healthy"})
        
        state.structural_memory = MagicMock()
        state.structural_memory.is_loaded = MagicMock(return_value=True)
        
        state.declarative_memory = MagicMock()
        state.declarative_memory.is_loaded = MagicMock(return_value=True)
        state.declarative_memory.get_invariants = MagicMock(return_value=["inv1", "inv2"])
        
        state.model_router = MagicMock()
        state.model_router.active_model = "test-model"
        
        llm = MagicMock()
        llm._anthropic = MagicMock()
        state.llm_client = llm
        
        git = MagicMock()
        git.get_status = AsyncMock(return_value={"branch": "main", "last_commit": "abc123"})
        state.git_manager = git
        
        sandbox = MagicMock()
        sandbox.status = MagicMock(return_value={"active_sandboxes": 0})
        state.sandbox_manager = sandbox
        
        return state
    
    @pytest.mark.asyncio
    async def test_check_all_healthy(self, mock_app_state):
        monitor = HealthMonitor(mock_app_state)
        results = await monitor.check_all()
        
        assert len(results) > 0
        assert "temporal_memory" in results
        assert results["temporal_memory"].status == HealthStatus.HEALTHY
    
    @pytest.mark.asyncio
    async def test_check_structural_not_loaded(self, mock_app_state):
        mock_app_state.structural_memory.is_loaded = MagicMock(return_value=False)
        monitor = HealthMonitor(mock_app_state)
        results = await monitor.check_all()
        
        assert results["structural_memory"].status == HealthStatus.DEGRADED
    
    @pytest.mark.asyncio
    async def test_check_llm_no_providers(self, mock_app_state):
        mock_app_state.llm_client._anthropic = None
        mock_app_state.llm_client._openai = None
        monitor = HealthMonitor(mock_app_state)
        results = await monitor.check_all()
        
        assert results["llm_clients"].status == HealthStatus.DEGRADED
    
    @pytest.mark.asyncio
    async def test_summary_healthy(self, mock_app_state):
        monitor = HealthMonitor(mock_app_state)
        await monitor.check_all()
        summary = monitor.get_summary()
        
        assert summary["overall"] == "healthy"
        assert "components" in summary
    
    @pytest.mark.asyncio
    async def test_summary_degraded(self, mock_app_state):
        mock_app_state.structural_memory.is_loaded = MagicMock(return_value=False)
        monitor = HealthMonitor(mock_app_state)
        await monitor.check_all()
        summary = monitor.get_summary()
        
        assert summary["overall"] == "degraded"
    
    @pytest.mark.asyncio
    async def test_start_stop(self, mock_app_state):
        monitor = HealthMonitor(mock_app_state, check_interval=0.1)
        await monitor.start()
        await asyncio.sleep(0.15)
        await monitor.stop()
    
    def test_component_health_to_dict(self):
        health = ComponentHealth(
            name="test",
            status=HealthStatus.HEALTHY,
            latency_ms=45.0,
            last_check=time.time(),
            message="OK",
            metadata={"version": "1.0"}
        )
        assert health.status == HealthStatus.HEALTHY
        assert health.name == "test"
