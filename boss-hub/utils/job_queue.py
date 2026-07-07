"""Background job queue with priority support.

In-memory queue with optional Redis backend for production.
Supports job states: pending, running, completed, failed, cancelled.
"""

import asyncio
import time
import uuid
import logging
from typing import Dict, Any, Optional, Callable, List
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime, timezone
import json


logger = logging.getLogger("boss_hub.jobs")


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


class JobPriority(int, Enum):
    LOW = 3
    MEDIUM = 2
    HIGH = 1
    URGENT = 0


@dataclass
class Job:
    """Represents a background job.
    
    Lower priority value = higher priority (0 = urgent).
    """
    id: str
    name: str
    payload: Dict[str, Any]
    priority: JobPriority = JobPriority.MEDIUM
    status: JobStatus = JobStatus.PENDING
    created_at: float = field(default_factory=lambda: time.time())
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    result: Optional[Any] = None
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 0
    timeout: Optional[float] = None
    worker_id: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status.value,
            "priority": self.priority.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "result": self.result,
            "error": self.error,
            "retry_count": self.retry_count,
            "timeout": self.timeout,
        }


class JobQueue:
    """Priority job queue with optional Redis backend.
    
    Jobs are processed by workers in priority order (urgent first).
    Supports concurrent worker execution with configurable max workers.
    """
    
    def __init__(
        self,
        max_workers: int = 4,
        redis_url: Optional[str] = None,
        default_timeout: float = 300.0
    ):
        self.max_workers = max_workers
        self.redis_url = redis_url
        self.default_timeout = default_timeout
        
        # In-memory storage
        self._jobs: Dict[str, Job] = {}
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._handlers: Dict[str, Callable] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._semaphore = asyncio.Semaphore(max_workers)
        
        # Metrics
        self._metrics = {
            "submitted": 0,
            "completed": 0,
            "failed": 0,
            "cancelled": 0,
        }
    
    async def start(self):
        """Start the job processing loop."""
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._process_loop())
        logger.info(f"Job queue started with {self.max_workers} workers")
    
    async def stop(self):
        """Stop the job processing loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        
        # Cancel pending jobs
        for job in self._jobs.values():
            if job.status == JobStatus.PENDING:
                job.status = JobStatus.CANCELLED
                job.completed_at = time.time()
        
        logger.info("Job queue stopped")
    
    async def submit(
        self,
        name: str,
        payload: Dict[str, Any],
        priority: JobPriority = JobPriority.MEDIUM,
        timeout: Optional[float] = None,
        max_retries: int = 0
    ) -> str:
        """Submit a job to the queue.
        
        Args:
            name: Job type (must have registered handler)
            payload: Job arguments
            priority: Urgency (lower = higher priority)
            timeout: Max execution time in seconds
            max_retries: Number of retries on failure
            
        Returns:
            Job ID
        """
        job_id = str(uuid.uuid4())
        job = Job(
            id=job_id,
            name=name,
            payload=payload,
            priority=priority,
            timeout=timeout or self.default_timeout,
            max_retries=max_retries
        )
        
        self._jobs[job_id] = job
        # PriorityQueue is a min-heap: lower value = higher priority
        await self._queue.put((priority.value, time.time(), job_id))
        self._metrics["submitted"] += 1
        
        logger.info(f"Job submitted: {job_id} ({name}) priority={priority.value}")
        
        from events.websocket import event_bus
        await event_bus.broadcast("job_update", {
            "job_id": job_id,
            "status": "pending",
            "name": name,
            "timestamp": time.time()
        })
        
        return job_id
    
    def register_handler(self, name: str, handler: Callable):
        """Register a handler function for a job type.
        
        Handler signature: async handler(payload: Dict) -> Any
        """
        self._handlers[name] = handler
        logger.info(f"Registered handler for job type: {name}")
    
    def get_job(self, job_id: str) -> Optional[Job]:
        """Get job by ID."""
        return self._jobs.get(job_id)
    
    def list_jobs(
        self,
        status: Optional[JobStatus] = None,
        name: Optional[str] = None,
        limit: int = 50
    ) -> List[Job]:
        """List jobs with optional filtering."""
        jobs = list(self._jobs.values())
        
        if status:
            jobs = [j for j in jobs if j.status == status]
        if name:
            jobs = [j for j in jobs if j.name == name]
        
        # Sort by created_at descending
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return jobs[:limit]
    
    async def cancel(self, job_id: str) -> bool:
        """Cancel a pending job."""
        job = self._jobs.get(job_id)
        if not job or job.status != JobStatus.PENDING:
            return False
        
        job.status = JobStatus.CANCELLED
        job.completed_at = time.time()
        self._metrics["cancelled"] += 1
        
        logger.info(f"Job cancelled: {job_id}")
        return True
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get queue metrics."""
        return {
            "metrics": self._metrics,
            "pending": len([j for j in self._jobs.values() if j.status == JobStatus.PENDING]),
            "running": len([j for j in self._jobs.values() if j.status == JobStatus.RUNNING]),
            "completed": len([j for j in self._jobs.values() if j.status == JobStatus.COMPLETED]),
            "failed": len([j for j in self._jobs.values() if j.status == JobStatus.FAILED]),
            "max_workers": self.max_workers,
        }
    
    async def _process_loop(self):
        """Main processing loop."""
        while self._running:
            try:
                # Get next job from queue (with timeout to allow checking _running)
                try:
                    priority, _, job_id = await asyncio.wait_for(
                        self._queue.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue
                
                job = self._jobs.get(job_id)
                if not job or job.status != JobStatus.PENDING:
                    continue
                
                # Process with semaphore (limits concurrent workers)
                asyncio.create_task(self._execute_job(job))
                
            except Exception as e:
                logger.error(f"Job processing error: {e}")
    
    async def _execute_job(self, job: Job):
        """Execute a single job with timeout and retry logic."""
        async with self._semaphore:
            handler = self._handlers.get(job.name)
            if not handler:
                job.status = JobStatus.FAILED
                job.error = f"No handler registered for job type: {job.name}"
                job.completed_at = time.time()
                self._metrics["failed"] += 1
                logger.error(f"No handler for job {job.id}: {job.name}")
                return
            
            job.status = JobStatus.RUNNING
            job.started_at = time.time()
            
            from events.websocket import event_bus
            await event_bus.broadcast("job_update", {
                "job_id": job.id,
                "status": "running",
                "timestamp": time.time()
            })
            
            logger.info(f"Job started: {job.id} ({job.name})")
            
            try:
                # Execute with timeout
                result = await asyncio.wait_for(
                    handler(job.payload),
                    timeout=job.timeout
                )
                
                job.result = result
                job.status = JobStatus.COMPLETED
                job.completed_at = time.time()
                self._metrics["completed"] += 1
                
                logger.info(f"Job completed: {job.id} ({job.name})")
                
                await event_bus.broadcast("job_update", {
                    "job_id": job.id,
                    "status": "completed",
                    "duration_ms": (job.completed_at - job.started_at) * 1000,
                    "timestamp": time.time()
                })
                
            except asyncio.TimeoutError:
                job.status = JobStatus.TIMEOUT
                job.error = f"Timed out after {job.timeout}s"
                job.completed_at = time.time()
                self._metrics["failed"] += 1
                logger.warning(f"Job timed out: {job.id}")
                
                await self._maybe_retry(job)
                
            except Exception as e:
                job.error = str(e)
                job.completed_at = time.time()
                self._metrics["failed"] += 1
                logger.error(f"Job failed: {job.id} - {e}")
                
                await self._maybe_retry(job)
    
    async def _maybe_retry(self, job: Job):
        """Retry job if retries remaining."""
        if job.retry_count < job.max_retries:
            job.retry_count += 1
            job.status = JobStatus.PENDING
            job.started_at = None
            job.completed_at = None
            job.error = None
            
            # Re-queue with same priority
            await self._queue.put((job.priority.value, time.time(), job.id))
            
            logger.info(f"Job retry scheduled: {job.id} (attempt {job.retry_count}/{job.max_retries})")
        else:
            job.status = JobStatus.FAILED
            
            from events.websocket import event_bus
            await event_bus.broadcast("job_update", {
                "job_id": job.id,
                "status": "failed",
                "error": job.error,
                "timestamp": time.time()
            })
