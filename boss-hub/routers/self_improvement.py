"""Self-Improvement Router - Endpoints for system self-modification."""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any, List

router = APIRouter(prefix="/v1/self-improvement", tags=["self-improvement"])


class AnalyzeRequest(BaseModel):
    prompt: str  # e.g. "improve error handling in adapters"


class AnalyzeResponse(BaseModel):
    improvement_id: str
    status: str
    target_file: Optional[str] = None
    description: Optional[str] = None
    reason: Optional[str] = None
    risk: Optional[str] = None


class DiffRequest(BaseModel):
    target_file: str
    description: str


class DiffResponse(BaseModel):
    diff: str
    target_file: str
    description: str


class ApplyRequest(BaseModel):
    target_file: str
    diff: str
    description: str
    reason: str
    risk_level: str = "medium"
    files_affected: List[str] = []
    auto_approve: bool = False


class ApplyResponse(BaseModel):
    pipeline_id: str
    status: str
    message: str
    commit_hash: Optional[str] = None
    violations: List[Dict] = []


class RollbackRequest(BaseModel):
    reason: str = "User requested rollback"


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_codebase(request: Request, body: AnalyzeRequest):
    """Analyze codebase and propose an improvement."""
    engine = request.app.state.improvement_engine
    
    result = await engine.analyze_codebase(body.prompt)
    
    return AnalyzeResponse(
        improvement_id=f"imp-{hash(body.prompt) & 0xFFFFFFFF}",
        status="proposed",
        target_file=result.get("target_file"),
        description=result.get("description"),
        reason=result.get("reason"),
        risk=result.get("risk")
    )


@router.post("/diff", response_model=DiffResponse)
async def generate_diff(request: Request, body: DiffRequest):
    """Generate a diff for a described change."""
    engine = request.app.state.improvement_engine
    
    diff = await engine.generate_diff(
        target_file=body.target_file,
        description=body.description
    )
    
    return DiffResponse(
        diff=diff,
        target_file=body.target_file,
        description=body.description
    )


@router.post("/apply", response_model=ApplyResponse)
async def apply_improvement(request: Request, body: ApplyRequest):
    """Apply an improvement through the full pipeline."""
    from self_improvement.engine import ImprovementPlan
    
    engine = request.app.state.improvement_engine
    
    plan = ImprovementPlan(
        target_file=body.target_file,
        description=body.description,
        reason=body.reason,
        diff=body.diff,
        risk_level=body.risk_level,
        files_affected=body.files_affected or [body.target_file]
    )
    
    result = await engine.execute_pipeline(
        plan=plan,
        auto_approve=body.auto_approve
    )
    
    return ApplyResponse(
        pipeline_id=result["pipeline_id"],
        status=result["status"],
        message=result["message"],
        commit_hash=result.get("commit"),
        violations=result.get("violations", [])
    )


@router.post("/rollback")
async def rollback_improvement(request: Request, body: RollbackRequest):
    """Rollback the last improvement."""
    engine = request.app.state.improvement_engine
    
    result = await engine.rollback_last(reason=body.reason)
    
    return result


@router.get("/git/status")
async def git_status(request: Request):
    """Get git repository status."""
    git = request.app.state.git_manager
    return await git.get_status()


@router.post("/git/commit")
async def git_commit(request: Request, message: Optional[str] = None):
    """Manually trigger auto-commit."""
    git = request.app.state.git_manager
    commit = await git.auto_commit_changes(message=message)
    
    if commit:
        return {
            "status": "committed",
            "hash": commit.hash,
            "message": commit.message,
            "files": commit.files_changed
        }
    
    return {"status": "no_changes", "message": "Nothing to commit"}


@router.get("/git/commits")
async def git_commits(request: Request, limit: int = 20):
    """List recent commits."""
    git = request.app.state.git_manager
    commits = await git.get_commits(limit=limit)
    
    return {
        "commits": [
            {
                "hash": c.hash,
                "message": c.message,
                "timestamp": c.timestamp,
                "branch": c.branch
            }
            for c in commits
        ]
    }


@router.get("/git/tags")
async def git_tags(request: Request):
    """List all tags."""
    git = request.app.state.git_manager
    tags = await git.list_tags()
    
    return {"tags": tags}
