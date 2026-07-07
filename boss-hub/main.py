"""
Boss Hub - Central Orchestrator for Boss LLM Autonomous System
FastAPI application with model router, intent classifier, and state machine.
"""

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path
from contextlib import asynccontextmanager
import asyncio
from typing import Optional
from enum import Enum
from dotenv import load_dotenv

load_dotenv()

from routers import chat, tasks, memory, graph, upgrade, admin, webui, browser, self_improvement
from config.models import ModelRouter
from config.settings import settings
from memory.temporal import TemporalMemoryClient
from memory.structural import StructuralMemoryClient
from memory.declarative import DeclarativeMemoryClient
from guardrails.invariants import InvariantChecker
from guardrails.sandbox import SandboxManager
from llm.unified_client import UnifiedLLMClient
from version_control.git_manager import GitManager
from self_improvement.engine import SelfImprovementEngine
from events.websocket import event_bus
from ecc.agent_discovery import AgentDiscovery
from communication.whatsapp import WhatsAppGateway
from monitoring.health import HealthMonitor
from monitoring.metrics import metrics
from communication.telegram import TelegramGateway
from config.watcher import ConfigWatcher
from utils.logging_config import setup_logging
from utils.job_queue import JobQueue, JobPriority, JobStatus
from middleware.tracing import RequestTracingMiddleware
from middleware.auth import APIKeyAuthMiddleware
from middleware.rate_limit import RateLimitMiddleware


class SystemState(str, Enum):
    STABLE = "stable"
    UPGRADING = "upgrading"
    SANDBOX_ACTIVE = "sandbox_active"
    SAFE_MODE = "safe_mode"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize services on startup, cleanup on shutdown."""
    # Startup
    app.state.model_router = ModelRouter()
    app.state.temporal_memory = TemporalMemoryClient(settings.CLAUDE_MEM_URL)
    app.state.structural_memory = StructuralMemoryClient(settings.GRAPHIFY_PATH)
    app.state.declarative_memory = DeclarativeMemoryClient(settings.SPEC_PATH)
    app.state.invariant_checker = InvariantChecker(settings.SPEC_PATH)
    app.state.sandbox_manager = SandboxManager()
    app.state.system_state = SystemState.STABLE
    
    # Phase 02: LLM Client
    app.state.llm_client = UnifiedLLMClient(
        anthropic_key=settings.ANTHROPIC_API_KEY,
        openai_key=settings.OPENAI_API_KEY,
        openrouter_key=settings.OPENROUTER_API_KEY
    )
    
    # Phase 02: Git Manager
    app.state.git_manager = GitManager(
        repo_path=str(settings.CODES_PATH),
        auto_commit=True
    )
    await app.state.git_manager.initialize()
    
    # Phase 02: Self-Improvement Engine
    app.state.improvement_engine = SelfImprovementEngine(
        llm_client=app.state.llm_client,
        git_manager=app.state.git_manager,
        invariant_checker=app.state.invariant_checker,
        model_config=app.state.model_router.get_model()
    )
    
    # Phase 02: WebSocket Event Bus
    app.state.event_bus = event_bus
    
    # Phase 02: ECC Agent Discovery
    app.state.ecc_discovery = AgentDiscovery(settings.ECC_PATH)
    await app.state.ecc_discovery.scan()
    
    # Phase 03: Health Monitor
    app.state.health_monitor = HealthMonitor(app.state, check_interval=30)
    await app.state.health_monitor.start()
    
    # Phase 04: Config Watcher
    watch_paths = [
        Path(settings.CODES_PATH) / "boss-hub" / "config" / "models.yaml",
        Path(settings.CODES_PATH) / "SPEC.md",
        Path(settings.CODES_PATH) / ".env",
    ]
    app.state.config_watcher = ConfigWatcher(
        watch_paths=[p for p in watch_paths if p.exists()],
        check_interval=10,
        app_state=app.state
    )
    await app.state.config_watcher.start()
    
    # Phase 04: Background Job Queue
    app.state.job_queue = JobQueue(max_workers=4)
    
    # Register job handlers
    async def handle_adapter_task(payload: dict):
        from adapters.runtime import AdapterRuntime
        runtime = AdapterRuntime(app.state)
        return await runtime.run(payload.get("prompt", ""))
    
    app.state.job_queue.register_handler("adapter_task", handle_adapter_task)
    await app.state.job_queue.start()
    
    # Phase 03: Communication Gateways (conditional)
    if settings.WHATSAPP_TOKEN:
        app.state.whatsapp = WhatsAppGateway(
            account_sid="",
            auth_token=settings.WHATSAPP_TOKEN,
            phone_number_id="",
            verify_token="boss-hub",
            boss_hub_url=f"http://{settings.HOST}:{settings.PORT}"
        )
        app.include_router(app.state.whatsapp.get_router())
    
    if settings.TELEGRAM_TOKEN:
        app.state.telegram = TelegramGateway(
            bot_token=settings.TELEGRAM_TOKEN,
            boss_hub_url=f"http://{settings.HOST}:{settings.PORT}"
        )
        app.include_router(app.state.telegram.get_router())
    
    # Load SPEC.md invariants
    await app.state.declarative_memory.load()
    
    # Phase 04: Structured Logging
    setup_logging(
        log_level=settings.LOG_LEVEL,
        log_dir=str(Path(settings.CODES_PATH) / "boss-hub" / "logs") if settings.LOG_DIR else None,
        enable_console=True
    )
    
    print("Boss Hub initialized successfully")
    yield
    # Shutdown
    await app.state.temporal_memory.close()
    if hasattr(app.state, 'llm_client'):
        await app.state.llm_client.close()
    if hasattr(app.state, 'whatsapp'):
        await app.state.whatsapp.close()
    if hasattr(app.state, 'telegram'):
        await app.state.telegram.close()
    if hasattr(app.state, 'health_monitor'):
        await app.state.health_monitor.stop()
    if hasattr(app.state, 'config_watcher'):
        await app.state.config_watcher.stop()
    if hasattr(app.state, 'job_queue'):
        await app.state.job_queue.stop()
    print("Boss Hub shutdown complete")


app = FastAPI(
    title="Boss Hub",
    description="Central orchestrator for Boss LLM Autonomous System",
    version="0.1.0",
    lifespan=lifespan
)

# Phase 04: Production Middleware Stack
# 1. Request Tracing (outermost - captures timing)
app.add_middleware(
    RequestTracingMiddleware,
    exclude_paths=["/health", "/metrics", "/static/", "/favicon.ico"]
)

# 2. Rate Limiting
app.add_middleware(
    RateLimitMiddleware,
    default_capacity=60,
    default_refill=1.0,
    endpoint_limits={
        "/v1/chat": (30, 0.5),      # 30/min
        "/v1/task": (20, 0.33),     # 20/min
    }
)

# 3. API Key Auth (protects admin/v1 endpoints)
app.add_middleware(
    APIKeyAuthMiddleware,
    protected_prefixes=["/admin/", "/v1/"],
    exclude_paths=["/health", "/metrics", "/docs", "/openapi.json", "/ws", "/", "/chat", "/dashboard"]
)

# CORS for web UI and external integrations
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if hasattr(settings, 'CORS_ORIGINS') else ["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)

# Static files and templates
BASE_DIR = Path(__file__).parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

# Include routers
app.include_router(webui.router, tags=["webui"])
app.include_router(chat.router, prefix="/v1", tags=["chat"])
app.include_router(tasks.router, prefix="/v1", tags=["tasks"])
app.include_router(memory.router, prefix="/v1", tags=["memory"])
app.include_router(graph.router, prefix="/v1", tags=["graph"])
app.include_router(upgrade.router, prefix="/v1", tags=["upgrade"])
app.include_router(self_improvement.router, tags=["self-improvement"])
app.include_router(browser.router, prefix="/v1", tags=["browser"])
app.include_router(admin.router, prefix="/admin", tags=["admin"])


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket for real-time event broadcast."""
    await event_bus.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Echo back with event wrapping
            await event_bus.send_to(websocket, "echo", {"message": data})
    except WebSocketDisconnect:
        await event_bus.disconnect(websocket)


@app.get("/health")
async def health_check():
    """Comprehensive health check endpoint."""
    if hasattr(app.state, 'health_monitor'):
        summary = app.state.health_monitor.get_summary()
        return {
            "status": summary.get("overall", "unknown"),
            "state": app.state.system_state.value,
            "components": summary.get("components", {}),
            "last_updated": summary.get("last_updated")
        }
    
    return {
        "status": "healthy",
        "state": app.state.system_state.value
    }


@app.get("/metrics")
async def prometheus_metrics():
    """Prometheus-compatible metrics endpoint."""
    return Response(
        content=metrics.to_prometheus(),
        media_type="text/plain; charset=utf-8"
    )


@app.get("/status")
async def system_status():
    """Detailed system status including model and memory state."""
    return {
        "state": app.state.system_state.value,
        "active_model": app.state.model_router.active_model,
        "model_tier": app.state.model_router.active_tier,
        "memory": {
            "temporal": await app.state.temporal_memory.health(),
            "structural": app.state.structural_memory.is_loaded(),
            "declarative": app.state.declarative_memory.is_loaded()
        },
        "invariants": app.state.invariant_checker.count(),
        "sandbox": app.state.sandbox_manager.status(),
        "git": await app.state.git_manager.get_status() if hasattr(app.state, 'git_manager') else None
    }


@app.get("/v1/ecc/agents")
async def list_ecc_agents(request: Request):
    """List all discovered ECC agents."""
    discovery = request.app.state.ecc_discovery
    agents = discovery.list_all()
    
    return {
        "total": len(agents),
        "agents": [
            {
                "id": a.id,
                "name": a.name,
                "description": a.description,
                "roles": a.roles,
                "tools": a.tools,
                "compatibility": a.compatibility,
                "tags": a.tags,
            }
            for a in agents
        ]
    }


@app.get("/v1/ecc/agents/{agent_id}")
async def get_ecc_agent(agent_id: str, request: Request):
    """Get a specific ECC agent."""
    discovery = request.app.state.ecc_discovery
    agent = discovery.get(agent_id)
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    return {
        "id": agent.id,
        "name": agent.name,
        "description": agent.description,
        "roles": agent.roles,
        "tools": agent.tools,
        "compatibility": agent.compatibility,
        "tags": agent.tags,
    }


@app.get("/v1/ecc/agents/search")
async def search_ecc_agents(request: Request, role: Optional[str] = None, tool: Optional[str] = None):
    """Search ECC agents by role or tool."""
    discovery = request.app.state.ecc_discovery
    
    if role:
        agents = discovery.find_by_role(role)
    elif tool:
        agents = discovery.find_by_tool(tool)
    else:
        agents = discovery.list_all()
    
    return {
        "total": len(agents),
        "agents": [
            {"id": a.id, "name": a.name, "roles": a.roles, "tools": a.tools}
            for a in agents
        ]
    }


@app.post("/admin/config/reload")
async def reload_config(request: Request, file: Optional[str] = None):
    """Hot-reload configuration files without restart."""
    watcher = request.app.state.config_watcher
    
    if file:
        from pathlib import Path
        result = await watcher.force_reload(Path(file))
    else:
        result = await watcher.force_reload()
    
    return {
        "status": "reloaded",
        "results": result,
        "watched_files": watcher.get_watched_files()
    }


@app.post("/v1/jobs")
async def create_job(request: Request):
    """Submit a background job."""
    body = await request.json()
    queue = request.app.state.job_queue
    
    job_id = await queue.submit(
        name=body.get("name", "adapter_task"),
        payload=body.get("payload", {}),
        priority=JobPriority(body.get("priority", 2)),
        timeout=body.get("timeout"),
        max_retries=body.get("max_retries", 0)
    )
    
    return {"job_id": job_id, "status": "pending"}


@app.get("/v1/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    """Get job status and result."""
    queue = request.app.state.job_queue
    job = queue.get_job(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    
    return job.to_dict()


@app.get("/v1/jobs")
async def list_jobs(
    request: Request,
    status: Optional[str] = None,
    limit: int = 50
):
    """List recent jobs."""
    queue = request.app.state.job_queue
    
    status_filter = JobStatus(status) if status else None
    jobs = queue.list_jobs(status=status_filter, limit=limit)
    
    return {
        "jobs": [j.to_dict() for j in jobs],
        "metrics": queue.get_metrics()
    }


@app.post("/v1/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request):
    """Cancel a pending job."""
    queue = request.app.state.job_queue
    success = await queue.cancel(job_id)
    
    if not success:
        raise HTTPException(status_code=400, detail="Job cannot be cancelled (may not be pending)")
    
    return {"job_id": job_id, "status": "cancelled"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
