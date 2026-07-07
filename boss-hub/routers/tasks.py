"""Tasks router - Async task submission and management."""

from fastapi import APIRouter, Request, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from enum import Enum
import uuid
import asyncio
import time
from events.websocket import event_bus

router = APIRouter()


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"


class TaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskRequest(BaseModel):
    prompt: str
    adapter: Optional[str] = "omo"  # omo, omc, omx
    priority: TaskPriority = TaskPriority.MEDIUM
    timeout: Optional[int] = 60
    metadata: Optional[Dict[str, Any]] = None


class TaskResponse(BaseModel):
    task_id: str
    status: TaskStatus
    message: str


class TaskResult(BaseModel):
    task_id: str
    status: TaskStatus
    result: Optional[str] = None
    error: Optional[str] = None
    duration_ms: float
    model_used: Optional[str] = None


# In-memory task store (would be Redis in production)
_tasks: Dict[str, Dict[str, Any]] = {}


async def execute_task(task_id: str, task: TaskRequest, app_state):
    """Execute a task in the background."""
    _tasks[task_id]["status"] = TaskStatus.RUNNING
    
    await event_bus.broadcast("task_update", {
        "task_id": task_id,
        "status": "running",
        "adapter": task.adapter,
        "timestamp": time.time()
    })
    
    try:
        # Get adapter
        adapter_name = task.adapter
        if adapter_name == "omo":
            from adapters.omo import OmOAdapter
            adapter = OmOAdapter(app_state)
        elif adapter_name == "omc":
            from adapters.omc import OMCAdapter
            adapter = OMCAdapter(app_state)
        elif adapter_name == "omx":
            from adapters.omx import OMXAdapter
            adapter = OMXAdapter(app_state)
        else:
            raise ValueError(f"Unknown adapter: {adapter_name}")
        
        # Execute with timeout
        result = await asyncio.wait_for(
            adapter.execute(task.prompt),
            timeout=task.timeout
        )
        
        _tasks[task_id].update({
            "status": TaskStatus.COMPLETED,
            "result": result,
            "model_used": app_state.model_router.active_model
        })
        
        await event_bus.broadcast("task_update", {
            "task_id": task_id,
            "status": "completed",
            "success": True,
            "timestamp": time.time()
        })
        
    except asyncio.TimeoutError:
        _tasks[task_id].update({
            "status": TaskStatus.TIMEOUT,
            "error": f"Task timed out after {task.timeout}s"
        })
        await event_bus.broadcast("task_update", {
            "task_id": task_id,
            "status": "timeout",
            "timestamp": time.time()
        })
    except Exception as e:
        _tasks[task_id].update({
            "status": TaskStatus.FAILED,
            "error": str(e)
        })
        await event_bus.broadcast("task_update", {
            "task_id": task_id,
            "status": "failed",
            "error": str(e),
            "timestamp": time.time()
        })


@router.post("/task", response_model=TaskResponse)
async def create_task(
    request: Request,
    task: TaskRequest,
    background_tasks: BackgroundTasks
):
    """Submit an async task for execution."""
    task_id = str(uuid.uuid4())
    
    _tasks[task_id] = {
        "status": TaskStatus.PENDING,
        "request": task.dict(),
        "result": None,
        "error": None,
        "created_at": asyncio.get_event_loop().time()
    }
    
    # Queue for background execution
    background_tasks.add_task(
        execute_task,
        task_id,
        task,
        request.app.state
    )
    
    return TaskResponse(
        task_id=task_id,
        status=TaskStatus.PENDING,
        message="Task queued for execution"
    )


@router.get("/task/{task_id}", response_model=TaskResult)
async def get_task_status(task_id: str):
    """Get task status and result."""
    if task_id not in _tasks:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Task not found")
    
    task_data = _tasks[task_id]
    return TaskResult(
        task_id=task_id,
        status=task_data["status"],
        result=task_data.get("result"),
        error=task_data.get("error"),
        duration_ms=0,  # Would calculate actual duration
        model_used=task_data.get("model_used")
    )


@router.get("/tasks")
async def list_tasks(
    status: Optional[TaskStatus] = None,
    limit: int = 20
):
    """List tasks, optionally filtered by status."""
    tasks = list(_tasks.values())
    
    if status:
        tasks = [t for t in tasks if t["status"] == status]
    
    return {"tasks": tasks[:limit], "total": len(tasks)}


@router.delete("/task/{task_id}")
async def cancel_task(task_id: str):
    """Cancel a pending task."""
    if task_id not in _tasks:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Task not found")
    
    if _tasks[task_id]["status"] == TaskStatus.RUNNING:
        # Would need proper cancellation mechanism
        return {"message": "Cannot cancel running task"}
    
    _tasks[task_id]["status"] = TaskStatus.FAILED
    _tasks[task_id]["error"] = "Cancelled by user"
    
    return {"message": "Task cancelled", "task_id": task_id}
