"""Web UI Router - Dashboard and real-time updates."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
import json

router = APIRouter(tags=["webui"])

# Templates directory
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard page."""
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {"request": request, "title": "Boss LLM Dashboard"}
    )


@router.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    """Chat interface page."""
    return templates.TemplateResponse(
        request,
        "chat.html",
        {"request": request, "title": "Boss LLM Chat"}
    )


@router.get("/memory", response_class=HTMLResponse)
async def memory_page(request: Request):
    """Memory viewer page."""
    return templates.TemplateResponse(
        request,
        "memory.html",
        {"request": request, "title": "Boss LLM Memory"}
    )


@router.get("/graph", response_class=HTMLResponse)
async def graph_page(request: Request):
    """Knowledge graph explorer page."""
    return templates.TemplateResponse(
        request,
        "graph.html",
        {"request": request, "title": "Boss LLM Knowledge Graph"}
    )


@router.get("/upgrades", response_class=HTMLResponse)
async def upgrades_page(request: Request):
    """Upgrade management page."""
    return templates.TemplateResponse(
        request,
        "upgrades.html",
        {"request": request, "title": "Boss LLM Upgrades"}
    )


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    """Settings page."""
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"request": request, "title": "Boss LLM Settings"}
    )


@router.get("/api/dashboard-data")
async def dashboard_data(request: Request):
    """Get dashboard data for real-time updates."""
    app = request.app
    
    # Gather system info
    status = {
        "state": app.state.system_state.value,
        "active_model": app.state.model_router.active_model,
        "model_tier": app.state.model_router.active_tier.value,
        "memory": {
            "temporal": await app.state.temporal_memory.health(),
            "structural_loaded": app.state.structural_memory.is_loaded(),
            "declarative_loaded": app.state.declarative_memory.is_loaded()
        },
        "invariants": app.state.invariant_checker.count(),
        "sandbox": app.state.sandbox_manager.status()
    }
    
    return status
