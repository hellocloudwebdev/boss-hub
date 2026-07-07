"""Memory router - Access to temporal memory (claude-mem)."""

from fastapi import APIRouter, Request, Query
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

router = APIRouter()


class MemorySearchResult(BaseModel):
    observation_id: str
    content: str
    timestamp: float
    relevance_score: float
    metadata: Optional[Dict[str, Any]] = None


class MemoryTimelineEntry(BaseModel):
    id: str
    type: str
    content: str
    timestamp: float
    session_id: Optional[str] = None


@router.get("/memory/search", response_model=List[MemorySearchResult])
async def search_memory(
    request: Request,
    q: str = Query(..., description="Search query"),
    limit: int = Query(10, ge=1, le=100),
    session_id: Optional[str] = None
):
    """Search temporal memory for relevant observations."""
    temporal_memory = request.app.state.temporal_memory
    
    results = await temporal_memory.search(
        query=q,
        limit=limit,
        session_id=session_id
    )
    
    return [
        MemorySearchResult(
            observation_id=r.get("id", str(i)),
            content=r.get("content", ""),
            timestamp=r.get("timestamp", 0),
            relevance_score=r.get("score", 1.0),
            metadata=r.get("metadata")
        )
        for i, r in enumerate(results)
    ]


@router.get("/memory/timeline", response_model=List[MemoryTimelineEntry])
async def get_timeline(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    before: Optional[float] = None,
    after: Optional[float] = None,
    type_filter: Optional[str] = None
):
    """Get timeline of observations from temporal memory."""
    temporal_memory = request.app.state.temporal_memory
    
    entries = await temporal_memory.timeline(
        limit=limit,
        before=before,
        after=after,
        type_filter=type_filter
    )
    
    return [
        MemoryTimelineEntry(
            id=e.get("id", str(i)),
            type=e.get("type", "observation"),
            content=e.get("content", ""),
            timestamp=e.get("timestamp", 0),
            session_id=e.get("session_id")
        )
        for i, e in enumerate(entries)
    ]


@router.get("/memory/observation/{observation_id}")
async def get_observation(observation_id: str, request: Request):
    """Get a specific observation by ID."""
    temporal_memory = request.app.state.temporal_memory
    observation = await temporal_memory.get_observation(observation_id)
    
    if not observation:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Observation not found")
    
    return observation


@router.post("/memory/observation")
async def add_observation(
    request: Request,
    content: str,
    observation_type: str = "manual",
    metadata: Optional[Dict[str, Any]] = None
):
    """Manually add an observation to temporal memory."""
    temporal_memory = request.app.state.temporal_memory
    
    observation_id = await temporal_memory.add_observation(
        content=content,
        observation_type=observation_type,
        metadata=metadata or {}
    )
    
    return {"observation_id": observation_id, "status": "created"}
