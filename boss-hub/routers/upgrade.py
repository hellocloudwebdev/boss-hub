"""Upgrade router - Self-improvement and sandbox management."""

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from enum import Enum
import uuid
import asyncio
import time
from events.websocket import event_bus

router = APIRouter()


class UpgradeStatus(str, Enum):
    PROPOSED = "proposed"
    VALIDATING = "validating"
    SANDBOX = "sandbox"
    TESTING = "testing"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    DEPLOYING = "deploying"
    DEPLOYED = "deployed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class UpgradeProposal(BaseModel):
    target_file: str
    diff: str
    description: str
    reason: str
    risk_level: str = "medium"  # low, medium, high, critical


class UpgradeRequest(BaseModel):
    proposal: UpgradeProposal
    auto_approve: bool = False
    test_timeout: int = 300


class UpgradeResponse(BaseModel):
    upgrade_id: str
    status: UpgradeStatus
    message: str


class UpgradeResult(BaseModel):
    upgrade_id: str
    status: UpgradeStatus
    proposal: UpgradeProposal
    test_results: Optional[Dict[str, Any]] = None
    approval_required: bool
    approver: Optional[str] = None
    deployed_at: Optional[float] = None
    rolled_back_at: Optional[float] = None


# In-memory upgrade store
_upgrades: Dict[str, Dict[str, Any]] = {}


async def _broadcast_upgrade(upgrade_id: str, status: str, **kwargs):
    """Broadcast upgrade status to WebSocket clients."""
    await event_bus.broadcast("upgrade_update", {
        "upgrade_id": upgrade_id,
        "status": status,
        "timestamp": time.time(),
        **kwargs
    })


async def run_upgrade_pipeline(
    upgrade_id: str,
    request: UpgradeRequest,
    app_state
):
    """Execute the full upgrade pipeline in background."""
    upgrade = _upgrades[upgrade_id]
    
    try:
        # Step 1: Validate invariants
        upgrade["status"] = UpgradeStatus.VALIDATING
        await _broadcast_upgrade(upgrade_id, "validating")
        
        invariant_checker = app_state.invariant_checker
        
        violations = await invariant_checker.check_diff(request.proposal.diff)
        if violations:
            upgrade["status"] = UpgradeStatus.FAILED
            upgrade["test_results"] = {"invariant_violations": violations}
            await _broadcast_upgrade(upgrade_id, "failed", reason="invariant_violations")
            return
        
        # Step 2: Create sandbox
        upgrade["status"] = UpgradeStatus.SANDBOX
        await _broadcast_upgrade(upgrade_id, "sandbox")
        
        sandbox_manager = app_state.sandbox_manager
        
        sandbox_id = await sandbox_manager.create_sandbox()
        upgrade["sandbox_id"] = sandbox_id
        
        # Step 3: Apply diff in sandbox
        await sandbox_manager.apply_diff(
            sandbox_id,
            request.proposal.target_file,
            request.proposal.diff
        )
        
        # Step 4: Run tests
        upgrade["status"] = UpgradeStatus.TESTING
        await _broadcast_upgrade(upgrade_id, "testing")
        
        test_results = await sandbox_manager.run_tests(
            sandbox_id,
            timeout=request.test_timeout
        )
        upgrade["test_results"] = test_results
        
        # Step 5: Check if tests passed
        if not test_results.get("passed", False):
            upgrade["status"] = UpgradeStatus.FAILED
            upgrade["test_results"]["error"] = "Tests failed in sandbox"
            await _broadcast_upgrade(upgrade_id, "failed", reason="tests_failed")
            await sandbox_manager.destroy_sandbox(sandbox_id)
            return
        
        # Step 6: Request approval
        upgrade["status"] = UpgradeStatus.PENDING_APPROVAL
        await _broadcast_upgrade(upgrade_id, "pending_approval")
        
        upgrade["approval_required"] = not request.auto_approve
        
        # Notify via clawhip
        if app_state.clawhip_webhook:
            # Would send notification here
            pass
        
        # If auto-approve, continue
        if request.auto_approve:
            await deploy_upgrade(upgrade_id, "auto", app_state)
        
    except Exception as e:
        upgrade["status"] = UpgradeStatus.FAILED
        upgrade["test_results"] = {"error": str(e)}
        await _broadcast_upgrade(upgrade_id, "failed", reason=str(e))


async def deploy_upgrade(
    upgrade_id: str,
    approver: str,
    app_state
):
    """Deploy approved upgrade."""
    upgrade = _upgrades[upgrade_id]
    
    upgrade["status"] = UpgradeStatus.DEPLOYING
    upgrade["approver"] = approver
    
    try:
        sandbox_manager = app_state.sandbox_manager
        sandbox_id = upgrade["sandbox_id"]
        
        # Deploy from sandbox
        await sandbox_manager.deploy(sandbox_id)
        
        upgrade["status"] = UpgradeStatus.DEPLOYED
        upgrade["deployed_at"] = asyncio.get_event_loop().time()
        
        # Cleanup sandbox
        await sandbox_manager.destroy_sandbox(sandbox_id)
        
    except Exception as e:
        upgrade["status"] = UpgradeStatus.FAILED
        upgrade["test_results"]["deploy_error"] = str(e)
        
        # Attempt rollback
        await rollback_upgrade(upgrade_id, app_state)


async def rollback_upgrade(upgrade_id: str, app_state):
    """Rollback a failed deployment."""
    upgrade = _upgrades[upgrade_id]
    
    try:
        # Git revert would happen here
        upgrade["status"] = UpgradeStatus.ROLLED_BACK
        upgrade["rolled_back_at"] = asyncio.get_event_loop().time()
    except Exception as e:
        upgrade["test_results"]["rollback_error"] = str(e)


@router.post("/upgrade", response_model=UpgradeResponse)
async def propose_upgrade(
    request: Request,
    upgrade_request: UpgradeRequest,
    background_tasks: BackgroundTasks
):
    """Propose a self-upgrade with diff."""
    # Check system state
    if request.app.state.system_state.value == "safe_mode":
        raise HTTPException(
            status_code=503,
            detail="System in safe mode. Upgrades disabled."
        )
    
    upgrade_id = str(uuid.uuid4())
    
    _upgrades[upgrade_id] = {
        "status": UpgradeStatus.PROPOSED,
        "proposal": upgrade_request.proposal.dict(),
        "test_results": None,
        "approval_required": True,
        "approver": None,
        "sandbox_id": None
    }
    
    # Start upgrade pipeline in background
    background_tasks.add_task(
        run_upgrade_pipeline,
        upgrade_id,
        upgrade_request,
        request.app.state
    )
    
    return UpgradeResponse(
        upgrade_id=upgrade_id,
        status=UpgradeStatus.PROPOSED,
        message="Upgrade proposed and validation started"
    )


@router.get("/upgrade/{upgrade_id}", response_model=UpgradeResult)
async def get_upgrade_status(upgrade_id: str):
    """Get upgrade status and results."""
    if upgrade_id not in _upgrades:
        raise HTTPException(status_code=404, detail="Upgrade not found")
    
    upgrade = _upgrades[upgrade_id]
    
    return UpgradeResult(
        upgrade_id=upgrade_id,
        status=upgrade["status"],
        proposal=UpgradeProposal(**upgrade["proposal"]),
        test_results=upgrade.get("test_results"),
        approval_required=upgrade.get("approval_required", True),
        approver=upgrade.get("approver"),
        deployed_at=upgrade.get("deployed_at"),
        rolled_back_at=upgrade.get("rolled_back_at")
    )


@router.post("/upgrade/{upgrade_id}/approve", response_model=UpgradeResponse)
async def approve_upgrade(
    upgrade_id: str,
    request: Request,
    background_tasks: BackgroundTasks
):
    """Approve a pending upgrade for deployment."""
    if upgrade_id not in _upgrades:
        raise HTTPException(status_code=404, detail="Upgrade not found")
    
    upgrade = _upgrades[upgrade_id]
    
    if upgrade["status"] != UpgradeStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=400,
            detail=f"Upgrade not pending approval. Current status: {upgrade['status']}"
        )
    
    # Queue deployment
    background_tasks.add_task(
        deploy_upgrade,
        upgrade_id,
        "user",
        request.app.state
    )
    
    return UpgradeResponse(
        upgrade_id=upgrade_id,
        status=UpgradeStatus.APPROVED,
        message="Upgrade approved, deployment started"
    )


@router.post("/upgrade/{upgrade_id}/reject")
async def reject_upgrade(upgrade_id: str, request: Request):
    """Reject a pending upgrade."""
    if upgrade_id not in _upgrades:
        raise HTTPException(status_code=404, detail="Upgrade not found")
    
    upgrade = _upgrades[upgrade_id]
    
    if upgrade["status"] != UpgradeStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=400,
            detail=f"Upgrade not pending approval. Current status: {upgrade['status']}"
        )
    
    # Cleanup sandbox
    if upgrade.get("sandbox_id"):
        sandbox_manager = request.app.state.sandbox_manager
        await sandbox_manager.destroy_sandbox(upgrade["sandbox_id"])
    
    upgrade["status"] = UpgradeStatus.FAILED
    upgrade["test_results"] = {"error": "Rejected by user"}
    
    return {"message": "Upgrade rejected", "upgrade_id": upgrade_id}


@router.post("/upgrade/{upgrade_id}/rollback")
async def manual_rollback(upgrade_id: str, request: Request):
    """Manually rollback a deployed upgrade."""
    if upgrade_id not in _upgrades:
        raise HTTPException(status_code=404, detail="Upgrade not found")
    
    upgrade = _upgrades[upgrade_id]
    
    if upgrade["status"] != UpgradeStatus.DEPLOYED:
        raise HTTPException(
            status_code=400,
            detail=f"Upgrade not deployed. Current status: {upgrade['status']}"
        )
    
    await rollback_upgrade(upgrade_id, request.app.state)
    
    return {"message": "Rollback initiated", "upgrade_id": upgrade_id}


@router.get("/upgrades")
async def list_upgrades(
    status: Optional[UpgradeStatus] = None,
    limit: int = 20
):
    """List upgrades, optionally filtered by status."""
    upgrades = [
        {"upgrade_id": uid, **data}
        for uid, data in _upgrades.items()
    ]
    
    if status:
        upgrades = [u for u in upgrades if u["status"] == status]
    
    return {"upgrades": upgrades[:limit], "total": len(upgrades)}
