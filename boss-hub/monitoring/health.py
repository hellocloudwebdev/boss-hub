"""Health Monitor - End-to-end system health checks."""

import asyncio
import time
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from enum import Enum
import subprocess
import httpx


class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class ComponentHealth:
    name: str
    status: HealthStatus
    latency_ms: float
    last_check: float
    message: str = ""
    metadata: Optional[Dict[str, Any]] = None


class HealthMonitor:
    """Monitors all system components and reports health status.
    
    Components monitored:
    - Temporal Memory (claude-mem)
    - Structural Memory (graphify)
    - Declarative Memory (cavekit/SPEC.md)
    - LLM Clients (Anthropic, OpenAI)
    - Worker Adapters (OmO, OMC, OMX)
    - Git Manager
    - Sandbox Manager
    - Event Bus
    """
    
    def __init__(self, app_state: Any, check_interval: int = 30):
        self.app_state = app_state
        self.check_interval = check_interval
        self._last_results: Dict[str, ComponentHealth] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
    
    async def start(self):
        """Start periodic health checks."""
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._check_loop())
    
    async def stop(self):
        """Stop periodic health checks."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
    
    async def _check_loop(self):
        """Background loop for periodic checks."""
        from events.websocket import event_bus
        
        while self._running:
            try:
                results = await self.check_all()
                
                # Broadcast if any component changed status
                for name, health in results.items():
                    prev = self._last_results.get(name)
                    if prev and prev.status != health.status:
                        await event_bus.broadcast("health_alert", {
                            "component": name,
                            "status": health.status.value,
                            "previous": prev.status.value,
                            "message": health.message,
                            "timestamp": time.time()
                        })
                
                self._last_results = results
                
            except Exception as e:
                print(f"Health check error: {e}")
            
            await asyncio.sleep(self.check_interval)
    
    async def check_all(self) -> Dict[str, ComponentHealth]:
        """Run all health checks in parallel.
        
        Returns:
            Dict mapping component name to ComponentHealth
        """
        checks = [
            self._check_temporal_memory(),
            self._check_structural_memory(),
            self._check_declarative_memory(),
            self._check_llm_clients(),
            self._check_git_manager(),
            self._check_sandbox(),
            self._check_docker(),
        ]
        
        results = await asyncio.gather(*checks, return_exceptions=True)
        
        health_map = {}
        for result in results:
            if isinstance(result, ComponentHealth):
                health_map[result.name] = result
            elif isinstance(result, Exception):
                health_map["unknown"] = ComponentHealth(
                    name="unknown",
                    status=HealthStatus.UNKNOWN,
                    latency_ms=0,
                    last_check=time.time(),
                    message=str(result)
                )
        
        return health_map
    
    async def _check_temporal_memory(self) -> ComponentHealth:
        """Check claude-mem temporal memory."""
        start = time.time()
        try:
            health = await self.app_state.temporal_memory.health()
            latency = (time.time() - start) * 1000
            
            if health.get("status") == "healthy":
                status = HealthStatus.HEALTHY
                message = "Connected"
            elif health.get("connected") is False:
                status = HealthStatus.DEGRADED
                message = "Not connected (optional)"
            else:
                status = HealthStatus.UNHEALTHY
                message = "Unhealthy"
            
            return ComponentHealth(
                name="temporal_memory",
                status=status,
                latency_ms=latency,
                last_check=time.time(),
                message=message,
                metadata=health
            )
        except Exception as e:
            return ComponentHealth(
                name="temporal_memory",
                status=HealthStatus.UNHEALTHY,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_structural_memory(self) -> ComponentHealth:
        """Check graphify structural memory."""
        start = time.time()
        try:
            loaded = self.app_state.structural_memory.is_loaded()
            latency = (time.time() - start) * 1000
            
            return ComponentHealth(
                name="structural_memory",
                status=HealthStatus.HEALTHY if loaded else HealthStatus.DEGRADED,
                latency_ms=latency,
                last_check=time.time(),
                message="Loaded" if loaded else "Not loaded (will load on demand)"
            )
        except Exception as e:
            return ComponentHealth(
                name="structural_memory",
                status=HealthStatus.UNHEALTHY,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_declarative_memory(self) -> ComponentHealth:
        """Check cavekit declarative memory."""
        start = time.time()
        try:
            loaded = self.app_state.declarative_memory.is_loaded()
            latency = (time.time() - start) * 1000
            
            invariants = len(self.app_state.declarative_memory.get_invariants())
            
            return ComponentHealth(
                name="declarative_memory",
                status=HealthStatus.HEALTHY if loaded else HealthStatus.DEGRADED,
                latency_ms=latency,
                last_check=time.time(),
                message=f"Loaded with {invariants} invariants" if loaded else "Not loaded",
                metadata={"invariants_count": invariants}
            )
        except Exception as e:
            return ComponentHealth(
                name="declarative_memory",
                status=HealthStatus.UNHEALTHY,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_llm_clients(self) -> ComponentHealth:
        """Check LLM client availability."""
        start = time.time()
        try:
            llm = self.app_state.llm_client
            
            providers = []
            if hasattr(llm, '_anthropic') and llm._anthropic:
                providers.append("anthropic")
            if hasattr(llm, '_openai') and llm._openai:
                providers.append("openai")
            
            latency = (time.time() - start) * 1000
            
            if providers:
                return ComponentHealth(
                    name="llm_clients",
                    status=HealthStatus.HEALTHY,
                    latency_ms=latency,
                    last_check=time.time(),
                    message=f"Available: {', '.join(providers)}",
                    metadata={"providers": providers}
                )
            else:
                return ComponentHealth(
                    name="llm_clients",
                    status=HealthStatus.DEGRADED,
                    latency_ms=latency,
                    last_check=time.time(),
                    message="No LLM providers configured"
                )
        except Exception as e:
            return ComponentHealth(
                name="llm_clients",
                status=HealthStatus.UNHEALTHY,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_git_manager(self) -> ComponentHealth:
        """Check git manager status."""
        start = time.time()
        try:
            git = self.app_state.git_manager
            status = await git.get_status()
            latency = (time.time() - start) * 1000
            
            return ComponentHealth(
                name="git_manager",
                status=HealthStatus.HEALTHY,
                latency_ms=latency,
                last_check=time.time(),
                message=f"Branch: {status.get('branch', 'unknown')}",
                metadata={"last_commit": status.get("last_commit", "")[:8]}
            )
        except Exception as e:
            return ComponentHealth(
                name="git_manager",
                status=HealthStatus.DEGRADED,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_sandbox(self) -> ComponentHealth:
        """Check sandbox manager."""
        start = time.time()
        try:
            sandbox = self.app_state.sandbox_manager
            status = sandbox.status()
            latency = (time.time() - start) * 1000
            
            return ComponentHealth(
                name="sandbox",
                status=HealthStatus.HEALTHY,
                latency_ms=latency,
                last_check=time.time(),
                message=f"{status.get('active_sandboxes', 0)} active sandboxes",
                metadata=status
            )
        except Exception as e:
            return ComponentHealth(
                name="sandbox",
                status=HealthStatus.DEGRADED,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    async def _check_docker(self) -> ComponentHealth:
        """Check Docker availability."""
        start = time.time()
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "version", "--format", "{{.Server.Version}}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)
            latency = (time.time() - start) * 1000
            
            if proc.returncode == 0:
                version = stdout.decode().strip()
                return ComponentHealth(
                    name="docker",
                    status=HealthStatus.HEALTHY,
                    latency_ms=latency,
                    last_check=time.time(),
                    message=f"Docker {version}",
                    metadata={"version": version}
                )
            else:
                return ComponentHealth(
                    name="docker",
                    status=HealthStatus.DEGRADED,
                    latency_ms=latency,
                    last_check=time.time(),
                    message="Docker not available"
                )
        except Exception as e:
            return ComponentHealth(
                name="docker",
                status=HealthStatus.DEGRADED,
                latency_ms=(time.time() - start) * 1000,
                last_check=time.time(),
                message=str(e)
            )
    
    def get_summary(self) -> Dict[str, Any]:
        """Get health summary."""
        if not self._last_results:
            return {"overall": HealthStatus.UNKNOWN.value, "components": {}}
        
        statuses = [h.status for h in self._last_results.values()]
        
        if any(s == HealthStatus.UNHEALTHY for s in statuses):
            overall = HealthStatus.UNHEALTHY
        elif any(s == HealthStatus.DEGRADED for s in statuses):
            overall = HealthStatus.DEGRADED
        else:
            overall = HealthStatus.HEALTHY
        
        return {
            "overall": overall.value,
            "components": {
                name: {
                    "status": h.status.value,
                    "latency_ms": round(h.latency_ms, 2),
                    "message": h.message,
                    "metadata": h.metadata
                }
                for name, h in self._last_results.items()
            },
            "last_updated": time.time()
        }
