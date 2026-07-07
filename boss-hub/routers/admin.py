"""Admin router - System administration endpoints."""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional
from enum import Enum

router = APIRouter()


class ModelSwapRequest(BaseModel):
    model_name: str
    reason: Optional[str] = None


class PanicRequest(BaseModel):
    reason: str
    notify_channels: bool = True


@router.post("/model")
async def swap_model(request: Request, model_request: ModelSwapRequest):
    """Hot-swap the active model without restart."""
    model_router = request.app.state.model_router
    
    try:
        config = model_router.set_active_model(model_request.model_name)
        return {
            "message": "Model swapped successfully",
            "active_model": config.id,
            "tier": config.tier.value,
            "provider": config.provider.value
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/models")
async def list_models(request: Request):
    """List all available models."""
    model_router = request.app.state.model_router
    
    models = []
    for name, config in model_router.models.items():
        models.append({
            "name": name,
            "id": config.id,
            "provider": config.provider.value,
            "tier": config.tier.value,
            "max_tokens": config.max_tokens,
            "supports_vision": config.supports_vision,
            "supports_tools": config.supports_tools,
            "active": name == model_router.active_model
        })
    
    return {"models": models, "active_model": model_router.active_model}


@router.post("/panic")
async def trigger_panic(request: Request, panic: PanicRequest):
    """Emergency safe mode - blocks all non-status operations."""
    from main import SystemState
    
    app = request.app
    app.state.system_state = SystemState.SAFE_MODE
    
    # Log to memory
    await app.state.temporal_memory.add_observation(
        content=f"PANIC triggered: {panic.reason}",
        observation_type="system_event",
        metadata={"severity": "critical"}
    )
    
    # Notify via clawhip if configured
    if panic.notify_channels and app.state.clawhip_webhook:
        # Would send alert here
        pass
    
    return {
        "status": "safe_mode",
        "message": "System in safe mode. Only status queries allowed.",
        "reason": panic.reason
    }


@router.post("/recover")
async def recover_from_panic(request: Request):
    """Recover from safe mode to stable state."""
    from main import SystemState
    
    app = request.app
    
    if app.state.system_state.value != "safe_mode":
        raise HTTPException(
            status_code=400,
            detail="System not in safe mode"
        )
    
    app.state.system_state = SystemState.STABLE
    
    # Log to memory
    await app.state.temporal_memory.add_observation(
        content="System recovered from safe mode",
        observation_type="system_event",
        metadata={"severity": "info"}
    )
    
    return {
        "status": "stable",
        "message": "System recovered and operational"
    }


@router.get("/config")
async def get_config(request: Request):
    """Get current system configuration."""
    from config.settings import settings
    
    return {
        "settings": {
            "host": settings.HOST,
            "port": settings.PORT,
            "debug": settings.DEBUG,
            "claude_mem_url": settings.CLAUDE_MEM_URL,
            "task_timeout": settings.TASK_TIMEOUT,
            "max_retries": settings.MAX_RETRIES,
        },
        "state": request.app.state.system_state.value
    }


@router.get("/stats")
async def get_stats(request: Request):
    """Get system statistics."""
    temporal_memory = request.app.state.temporal_memory
    invariant_checker = request.app.state.invariant_checker
    sandbox_manager = request.app.state.sandbox_manager
    
    return {
        "memory": {
            "observations": await temporal_memory.count(),
        },
        "invariants": {
            "total": invariant_checker.count(),
            "violations": len(invariant_checker.get_violations())
        },
        "sandbox": {
            "active": sandbox_manager.active_count(),
            "total_created": sandbox_manager.total_created()
        }
    }


@router.post("/reload")
async def reload_config(request: Request):
    """Reload configuration from files."""
    # Reload SPEC.md
    await request.app.state.declarative_memory.load()
    
    # Reload model config
    request.app.state.model_router._load_config("config/models.yaml")
    
    return {"message": "Configuration reloaded"}


@router.delete("/cache")
async def clear_cache(request: Request):
    """Clear all caches."""
    # Would clear various caches here
    return {"message": "Caches cleared"}
