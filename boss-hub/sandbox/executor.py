"""Sandbox Executor - Docker-based isolated task execution."""

import asyncio
import subprocess
import json
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass
from enum import Enum
import uuid
import time
import tempfile
import shutil


class SandboxStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    CLEANED = "cleaned"


@dataclass
class SandboxResult:
    status: SandboxStatus
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: float
    artifacts: List[str]
    error: Optional[str] = None


class SandboxExecutor:
    """Executes tasks in isolated Docker containers.
    
    Each sandbox:
    - Runs in a fresh container
    - Has no network access by default
    - Mounts codebase read-only
    - Collects stdout, stderr, artifacts
    - Auto-cleans after execution
    """
    
    def __init__(
        self,
        image: str = "python:3.11-slim",
        network: str = "none",
        timeout: int = 300,
        auto_cleanup: bool = True
    ):
        self.image = image
        self.network = network
        self.timeout = timeout
        self.auto_cleanup = auto_cleanup
        self._active: Dict[str, Dict[str, Any]] = {}
    
    async def execute(
        self,
        command: List[str],
        cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        mounts: Optional[List[tuple]] = None,
        artifacts: Optional[List[str]] = None
    ) -> SandboxResult:
        """Execute a command in a sandbox.
        
        Args:
            command: Command and arguments to run
            cwd: Working directory inside container
            env: Environment variables
            mounts: Additional mounts as [(host, container, mode), ...]
            artifacts: Files to collect after execution
            
        Returns:
            SandboxResult
        """
        sandbox_id = f"sb-{uuid.uuid4().hex[:8]}"
        start = time.time()
        
        self._active[sandbox_id] = {
            "id": sandbox_id,
            "status": SandboxStatus.CREATED,
            "created_at": start
        }
        
        # Create temp dir for artifacts
        temp_dir = tempfile.mkdtemp(prefix=f"boss-sandbox-{sandbox_id}-")
        
        try:
            # Build docker run command
            docker_cmd = [
                "docker", "run",
                "--rm",
                "--network", self.network,
                "--name", sandbox_id,
            ]
            
            # Mounts
            if mounts:
                for host_path, container_path, mode in mounts:
                    docker_cmd.extend(["-v", f"{host_path}:{container_path}:{mode}"])
            
            # Environment variables
            if env:
                for key, value in env.items():
                    docker_cmd.extend(["-e", f"{key}={value}"])
            
            # Working directory
            if cwd:
                docker_cmd.extend(["-w", cwd])
            
            # Artifacts collection mount
            docker_cmd.extend(["-v", f"{temp_dir}:/sandbox-artifacts:rw"])
            
            # Image and command
            docker_cmd.append(self.image)
            docker_cmd.extend(command)
            
            self._active[sandbox_id]["status"] = SandboxStatus.RUNNING
            
            # Run
            proc = await asyncio.create_subprocess_exec(
                *docker_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.timeout
            )
            
            duration_ms = (time.time() - start) * 1000
            
            # Collect artifacts
            collected = []
            if artifacts:
                for artifact in artifacts:
                    src = Path(temp_dir) / artifact
                    if src.exists():
                        dst = Path(temp_dir) / f"collected-{artifact}"
                        shutil.copy2(src, dst)
                        collected.append(str(dst))
            
            self._active[sandbox_id]["status"] = SandboxStatus.COMPLETED
            
            return SandboxResult(
                status=SandboxStatus.COMPLETED,
                stdout=stdout.decode(),
                stderr=stderr.decode(),
                exit_code=proc.returncode,
                duration_ms=duration_ms,
                artifacts=collected
            )
            
        except asyncio.TimeoutError:
            # Kill container
            await self._kill_container(sandbox_id)
            
            return SandboxResult(
                status=SandboxStatus.TIMEOUT,
                stdout="",
                stderr=f"Timeout after {self.timeout}s",
                exit_code=-1,
                duration_ms=self.timeout * 1000,
                artifacts=[],
                error="Execution timeout"
            )
            
        except Exception as e:
            return SandboxResult(
                status=SandboxStatus.FAILED,
                stdout="",
                stderr=str(e),
                exit_code=-1,
                duration_ms=(time.time() - start) * 1000,
                artifacts=[],
                error=str(e)
            )
            
        finally:
            # Cleanup
            if self.auto_cleanup:
                await self._cleanup(sandbox_id, temp_dir)
    
    async def execute_code(
        self,
        code: str,
        language: str = "python",
        env: Optional[Dict[str, str]] = None
    ) -> SandboxResult:
        """Execute code in sandbox.
        
        Args:
            code: Code string to execute
            language: Language (python, bash, node)
            env: Environment variables
            
        Returns:
            SandboxResult
        """
        # Write code to temp file
        ext = {"python": "py", "bash": "sh", "node": "js"}.get(language, "txt")
        temp_file = tempfile.NamedTemporaryFile(mode='w', suffix=f'.{ext}', delete=False)
        temp_file.write(code)
        temp_file.close()
        
        if language == "python":
            command = ["python", f"/code/script.{ext}"]
        elif language == "bash":
            command = ["bash", f"/code/script.{ext}"]
        elif language == "node":
            command = ["node", f"/code/script.{ext}"]
        else:
            command = ["cat", f"/code/script.{ext}"]
        
        result = await self.execute(
            command=command,
            mounts=[(temp_file.name, f"/code/script.{ext}", "ro")],
            env=env
        )
        
        # Cleanup temp file
        Path(temp_file.name).unlink(missing_ok=True)
        
        return result
    
    async def run_tests(
        self,
        test_path: str,
        test_framework: str = "pytest"
    ) -> SandboxResult:
        """Run tests in sandbox.
        
        Args:
            test_path: Path to test file/directory
            test_framework: pytest, unittest, etc.
            
        Returns:
            SandboxResult
        """
        test_path = Path(test_path).resolve()
        
        if not test_path.exists():
            return SandboxResult(
                status=SandboxStatus.FAILED,
                stdout="",
                stderr=f"Test path not found: {test_path}",
                exit_code=-1,
                duration_ms=0,
                artifacts=[],
                error="Test path not found"
            )
        
        if test_framework == "pytest":
            command = ["pytest", "-v", "/tests"]
        elif test_framework == "unittest":
            command = ["python", "-m", "unittest", "discover", "/tests"]
        else:
            command = [test_framework, "/tests"]
        
        return await self.execute(
            command=command,
            mounts=[(str(test_path.parent), "/tests", "ro")],
            cwd="/tests"
        )
    
    async def apply_and_test(
        self,
        diff: str,
        target_dir: str,
        test_command: List[str] = None
    ) -> SandboxResult:
        """Apply a diff and run tests.
        
        Args:
            diff: Unified diff string
            target_dir: Directory containing code
            test_command: Command to run tests
            
        Returns:
            SandboxResult
        """
        target_dir = Path(target_dir).resolve()
        
        # Write diff to temp file
        diff_file = tempfile.NamedTemporaryFile(mode='w', suffix='.diff', delete=False)
        diff_file.write(diff)
        diff_file.close()
        
        # Build apply + test command
        if test_command is None:
            test_command = ["pytest", "-v"]
        
        script = f"""#!/bin/bash
set -e
cd /workspace
patch -p1 < /tmp/patch.diff
{" ".join(test_command)}
"""
        
        script_file = tempfile.NamedTemporaryFile(mode='w', suffix='.sh', delete=False)
        script_file.write(script)
        script_file.close()
        
        result = await self.execute(
            command=["bash", "/tmp/apply-and-test.sh"],
            mounts=[
                (str(target_dir), "/workspace", "rw"),
                (diff_file.name, "/tmp/patch.diff", "ro"),
                (script_file.name, "/tmp/apply-and-test.sh", "ro")
            ],
            cwd="/workspace"
        )
        
        # Cleanup
        Path(diff_file.name).unlink(missing_ok=True)
        Path(script_file.name).unlink(missing_ok=True)
        
        return result
    
    async def _kill_container(self, sandbox_id: str):
        """Kill a running container."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "kill", sandbox_id,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL
            )
            await proc.communicate()
        except Exception:
            pass
    
    async def _cleanup(self, sandbox_id: str, temp_dir: str):
        """Cleanup sandbox resources."""
        self._active[sandbox_id]["status"] = SandboxStatus.CLEANED
        
        # Remove temp directory
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass
        
        # Remove container if still exists
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "rm", "-f", sandbox_id,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL
            )
            await proc.communicate()
        except Exception:
            pass
    
    def get_active(self) -> List[Dict[str, Any]]:
        """Get list of active sandboxes."""
        return [
            {"id": k, **{kk: vv for kk, vv in v.items() if kk != "id"}}
            for k, v in self._active.items()
            if v.get("status") not in [SandboxStatus.COMPLETED, SandboxStatus.CLEANED]
        ]
    
    def get_history(self) -> List[Dict[str, Any]]:
        """Get all sandbox execution history."""
        return list(self._active.values())
