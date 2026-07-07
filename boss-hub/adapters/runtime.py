"""Adapter Runtime - Real CLI invocation with fallback cascade."""

import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass
from enum import Enum
import time
import shutil

from .base import BaseAdapter, AdapterCapability, AdapterStatus, ExecutionResult


class InvocationMethod(str, Enum):
    NPX = "npx"           # Node.js packages
    PYTHON = "python"     # Python scripts
    RUST = "cargo"        # Rust binaries
    DOCKER = "docker"     # Containerized
    DIRECT = "direct"     # Direct binary path


@dataclass
class CLICommand:
    method: InvocationMethod
    binary: str
    args: List[str]
    cwd: Optional[Path] = None
    env: Optional[Dict[str, str]] = None


class AdapterRuntime:
    """Runtime executor for worker adapters with fallback cascade.
    
    Cascade order: OmO → OMC → OMX
    If primary fails, automatically tries secondary, then tertiary.
    """
    
    def __init__(self, app_state: Any):
        self.app_state = app_state
        self._adapters: Dict[str, BaseAdapter] = {}
        self._fallback_order = ["omo", "omc", "omx"]
        self._max_retries = 3
        self._timeout = 300
    
    def register(self, adapter: BaseAdapter):
        """Register an adapter."""
        self._adapters[adapter.name] = adapter
    
    async def execute_with_fallback(
        self,
        prompt: str,
        preferred: str = "omo",
        **kwargs
    ) -> ExecutionResult:
        """Execute with automatic fallback cascade.
        
        Args:
            prompt: Task prompt
            preferred: Preferred adapter name
            **kwargs: Execution parameters
            
        Returns:
            ExecutionResult from first successful adapter
        """
        # Build cascade order
        cascade = [preferred] + [a for a in self._fallback_order if a != preferred]
        
        last_error = None
        
        for adapter_name in cascade:
            adapter = self._adapters.get(adapter_name)
            
            if not adapter:
                continue
            
            # Check health
            healthy = await adapter.health_check()
            if not healthy:
                last_error = f"Adapter {adapter_name} unhealthy"
                continue
            
            # Try execution with retries
            for attempt in range(self._max_retries):
                try:
                    result = await adapter.execute(prompt, **kwargs)
                    
                    if result.success:
                        # Broadcast success via event bus
                        await self._broadcast(
                            "adapter_success",
                            {
                                "adapter": adapter_name,
                                "prompt": prompt[:100],
                                "duration_ms": result.duration_ms
                            }
                        )
                        return result
                    
                    last_error = result.error
                    
                except Exception as e:
                    last_error = str(e)
                    await asyncio.sleep(0.5 * (attempt + 1))  # Exponential backoff
        
        # All adapters failed
        await self._broadcast(
            "adapter_failure",
            {
                "prompt": prompt[:100],
                "error": last_error,
                "attempted": cascade
            }
        )
        
        return ExecutionResult(
            success=False,
            output="",
            error=f"All adapters failed. Last error: {last_error}",
            duration_ms=0
        )
    
    async def execute_parallel(
        self,
        prompt: str,
        adapters: List[str],
        **kwargs
    ) -> ExecutionResult:
        """Execute on multiple adapters in parallel, return best result.
        
        Args:
            prompt: Task prompt
            adapters: List of adapter names to try
            **kwargs: Execution parameters
            
        Returns:
            Best ExecutionResult
        """
        tasks = []
        for name in adapters:
            adapter = self._adapters.get(name)
            if adapter:
                tasks.append(self._execute_with_timeout(adapter, prompt, **kwargs))
        
        if not tasks:
            return ExecutionResult(
                success=False,
                output="",
                error="No valid adapters specified",
                duration_ms=0
            )
        
        # Race - return first successful result
        done, pending = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED,
            timeout=self._timeout
        )
        
        # Cancel pending
        for task in pending:
            task.cancel()
        
        # Check results
        for task in done:
            try:
                result = task.result()
                if result.success:
                    return result
            except Exception:
                continue
        
        # All failed
        return ExecutionResult(
            success=False,
            output="",
            error="All parallel executions failed",
            duration_ms=0
        )
    
    async def _execute_with_timeout(
        self,
        adapter: BaseAdapter,
        prompt: str,
        **kwargs
    ) -> ExecutionResult:
        """Execute with timeout wrapper."""
        try:
            return await asyncio.wait_for(
                adapter.execute(prompt, **kwargs),
                timeout=self._timeout
            )
        except asyncio.TimeoutError:
            return ExecutionResult(
                success=False,
                output="",
                error=f"Timeout after {self._timeout}s",
                duration_ms=self._timeout * 1000
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                output="",
                error=str(e),
                duration_ms=0
            )
    
    async def _broadcast(self, event: str, payload: dict):
        """Broadcast event if event bus available."""
        if hasattr(self.app_state, 'event_bus'):
            await self.app_state.event_bus.broadcast(event, payload)
    
    def detect_capabilities(self, prompt: str) -> List[AdapterCapability]:
        """Detect required capabilities from prompt."""
        capabilities = []
        prompt_lower = prompt.lower()
        
        if any(kw in prompt_lower for kw in ["code", "write", "implement", "refactor", "fix"]):
            capabilities.append(AdapterCapability.CODE_GENERATION)
        
        if any(kw in prompt_lower for kw in ["review", "audit", "check", "analyze code"]):
            capabilities.append(AdapterCapability.CODE_REVIEW)
        
        if any(kw in prompt_lower for kw in ["browser", "web", "scrape", "click", "navigate"]):
            capabilities.append(AdapterCapability.BROWSER_AUTOMATION)
        
        if any(kw in prompt_lower for kw in ["test", "pytest", "unittest"]):
            capabilities.append(AdapterCapability.TESTING)
        
        if any(kw in prompt_lower for kw in ["shell", "command", "run", "execute"]):
            capabilities.append(AdapterCapability.SHELL_EXECUTION)
        
        if any(kw in prompt_lower for kw in ["multi-agent", "team", "orchestrate"]):
            capabilities.append(AdapterCapability.MULTI_AGENT)
        
        if any(kw in prompt_lower for kw in ["ultrawork", "deep work", "intensive"]):
            capabilities.append(AdapterCapability.ULTRAWORK)
        
        return capabilities
    
    def select_adapter(
        self,
        capabilities: List[AdapterCapability],
        preferred: Optional[str] = None
    ) -> str:
        """Select best adapter based on required capabilities."""
        if preferred and preferred in self._adapters:
            adapter = self._adapters[preferred]
            if all(adapter.can_handle(c) for c in capabilities):
                return preferred
        
        # Score each adapter
        scores = {}
        for name, adapter in self._adapters.items():
            score = sum(1 for c in capabilities if adapter.can_handle(c))
            scores[name] = score
        
        # Return highest score
        if scores:
            return max(scores, key=scores.get)
        
        return self._fallback_order[0]


class CLIRunner:
    """Low-level CLI command runner with output capture."""
    
    @staticmethod
    async def run(
        cmd: CLICommand,
        timeout: int = 300,
        capture_output: bool = True
    ) -> Dict[str, Any]:
        """Run a CLI command.
        
        Args:
            cmd: CLICommand to execute
            timeout: Maximum execution time
            capture_output: Whether to capture stdout/stderr
            
        Returns:
            Dict with stdout, stderr, returncode, duration_ms
        """
        start = time.time()
        
        # Build full command
        if cmd.method == InvocationMethod.NPX:
            full_cmd = ["npx", cmd.binary] + cmd.args
        elif cmd.method == InvocationMethod.PYTHON:
            full_cmd = ["python", "-m", cmd.binary] + cmd.args
        elif cmd.method == InvocationMethod.RUST:
            full_cmd = ["cargo", "run", "--bin", cmd.binary, "--"] + cmd.args
        elif cmd.method == InvocationMethod.DOCKER:
            full_cmd = ["docker", "run", "--rm", cmd.binary] + cmd.args
        else:
            full_cmd = [cmd.binary] + cmd.args
        
        # Check binary exists
        if not shutil.which(full_cmd[0]):
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Binary not found: {full_cmd[0]}",
                "returncode": -1,
                "duration_ms": 0
            }
        
        try:
            proc = await asyncio.create_subprocess_exec(
                *full_cmd,
                stdout=asyncio.subprocess.PIPE if capture_output else None,
                stderr=asyncio.subprocess.PIPE if capture_output else None,
                cwd=str(cmd.cwd) if cmd.cwd else None,
                env={**dict(subprocess.os.environ), **(cmd.env or {})}
            )
            
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=timeout
            )
            
            duration_ms = (time.time() - start) * 1000
            
            return {
                "success": proc.returncode == 0,
                "stdout": stdout.decode() if stdout else "",
                "stderr": stderr.decode() if stderr else "",
                "returncode": proc.returncode,
                "duration_ms": duration_ms
            }
            
        except asyncio.TimeoutError:
            proc.kill()
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Timeout after {timeout}s",
                "returncode": -1,
                "duration_ms": timeout * 1000
            }
        except Exception as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": str(e),
                "returncode": -1,
                "duration_ms": (time.time() - start) * 1000
            }
