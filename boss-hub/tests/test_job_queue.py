"""Tests for background job queue."""

import pytest
import asyncio
import time
from utils.job_queue import JobQueue, Job, JobStatus, JobPriority


class TestJobQueue:
    """Test background job queue."""
    
    @pytest.fixture
    def queue(self):
        return JobQueue(max_workers=2, default_timeout=5.0)
    
    @pytest.mark.asyncio
    async def test_submit_and_process(self, queue):
        results = []
        
        async def handler(payload):
            await asyncio.sleep(0.01)
            results.append(payload["value"])
            return payload["value"] * 2
        
        queue.register_handler("double", handler)
        await queue.start()
        
        job_id = await queue.submit("double", {"value": 5})
        
        # Wait for processing
        await asyncio.sleep(0.1)
        
        job = queue.get_job(job_id)
        assert job.status == JobStatus.COMPLETED
        assert job.result == 10
        assert results == [5]
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_priority_order(self, queue):
        results = []
        
        async def handler(payload):
            results.append(payload["order"])
            await asyncio.sleep(0.01)
            return payload["order"]
        
        queue.register_handler("order_test", handler)
        await queue.start()
        
        # Submit in reverse priority order
        await queue.submit("order_test", {"order": 1}, priority=JobPriority.LOW)
        await queue.submit("order_test", {"order": 2}, priority=JobPriority.MEDIUM)
        await queue.submit("order_test", {"order": 3}, priority=JobPriority.HIGH)
        await queue.submit("order_test", {"order": 4}, priority=JobPriority.URGENT)
        
        await asyncio.sleep(0.3)
        
        # URGENT should be first, then HIGH, MEDIUM, LOW
        assert results[0] == 4  # URGENT
        assert results[1] == 3  # HIGH
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_timeout(self, queue):
        async def slow_handler(payload):
            await asyncio.sleep(10)  # Longer than timeout
            return "done"
        
        queue.register_handler("slow", slow_handler)
        await queue.start()
        
        job_id = await queue.submit("slow", {}, timeout=0.1)
        
        await asyncio.sleep(0.3)
        
        job = queue.get_job(job_id)
        assert job.status == JobStatus.TIMEOUT
        assert "Timed out" in job.error
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_retry_on_failure(self, queue):
        attempt_count = [0]
        
        async def failing_handler(payload):
            attempt_count[0] += 1
            raise ValueError("Intentional failure")
        
        queue.register_handler("fail", failing_handler)
        await queue.start()
        
        job_id = await queue.submit("fail", {}, max_retries=2)
        
        await asyncio.sleep(0.5)
        
        job = queue.get_job(job_id)
        assert job.status == JobStatus.FAILED
        assert attempt_count[0] == 3  # Initial + 2 retries
        assert job.retry_count == 2
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_cancel_pending(self, queue):
        async def slow_handler(payload):
            await asyncio.sleep(10)
            return "done"
        
        queue.register_handler("slow", slow_handler)
        await queue.start()
        
        job_id = await queue.submit("slow", {})
        
        # Cancel before it starts
        success = await queue.cancel(job_id)
        assert success
        
        job = queue.get_job(job_id)
        assert job.status == JobStatus.CANCELLED
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_cancel_running_fails(self, queue):
        async def handler(payload):
            await asyncio.sleep(0.5)
            return "done"
        
        queue.register_handler("running", handler)
        await queue.start()
        
        job_id = await queue.submit("running", {})
        await asyncio.sleep(0.1)  # Let it start
        
        success = await queue.cancel(job_id)
        assert not success  # Can't cancel running
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_list_jobs(self, queue):
        async def handler(payload):
            return payload
        
        queue.register_handler("echo", handler)
        await queue.start()
        
        id1 = await queue.submit("echo", {"id": 1})
        id2 = await queue.submit("echo", {"id": 2})
        
        await asyncio.sleep(0.1)
        
        all_jobs = queue.list_jobs()
        assert len(all_jobs) == 2
        
        completed = queue.list_jobs(status=JobStatus.COMPLETED)
        assert len(completed) >= 1
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_metrics(self, queue):
        async def handler(payload):
            return payload
        
        queue.register_handler("test", handler)
        await queue.start()
        
        await queue.submit("test", {})
        await asyncio.sleep(0.1)
        
        metrics = queue.get_metrics()
        assert metrics["submitted"] == 1
        assert metrics["completed"] == 1
        assert metrics["max_workers"] == 2
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_no_handler(self, queue):
        await queue.start()
        
        job_id = await queue.submit("unknown", {})
        await asyncio.sleep(0.1)
        
        job = queue.get_job(job_id)
        assert job.status == JobStatus.FAILED
        assert "No handler registered" in job.error
        
        await queue.stop()
    
    @pytest.mark.asyncio
    async def test_concurrent_workers(self, queue):
        start_times = []
        end_times = []
        
        async def handler(payload):
            start_times.append(time.time())
            await asyncio.sleep(0.1)
            end_times.append(time.time())
            return payload
        
        queue.register_handler("concurrent", handler)
        queue._semaphore = asyncio.Semaphore(2)
        await queue.start()
        
        # Submit 5 jobs
        for i in range(5):
            await queue.submit("concurrent", {"i": i})
        
        await asyncio.sleep(0.5)
        
        # With 2 workers, first 2 should start together, then 3rd starts when one finishes
        # At least first 2 start times should be very close
        assert len(start_times) == 5
        
        await queue.stop()
    
    def test_job_to_dict(self):
        job = Job(
            id="test-123",
            name="test",
            payload={"key": "value"},
            status=JobStatus.COMPLETED,
            result="done"
        )
        
        d = job.to_dict()
        assert d["id"] == "test-123"
        assert d["status"] == "completed"
        assert d["result"] == "done"
        assert "created_at" in d
