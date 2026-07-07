"""Sandbox Manager - Docker-based isolated execution environment."""

import subprocess
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
import uuid
import json
import time


class SandboxManager:
    """Manages Docker-based sandbox environments for testing self-upgrades.
    
    Each sandbox is an isolated Docker container that:
    - Has a copy of the boss-hub codebase
    - Can run tests independently
    - Has no network access by default
    - Is destroyed after use
    """
    
    def __init__(self, compose_path: str = "docker-compose.sandbox.yml"):
        self.compose_path = Path(compose_path)
        self._sandboxes: Dict[str, Dict[str, Any]] = {}
        self._total_created = 0
    
    def status(self) -> Dict[str, Any]:
        """Get sandbox manager status."""
        return {
            "active_sandboxes": len(self._sandboxes),
            "total_created": self._total_created
        }
    
    def active_count(self) -> int:
        """Get count of active sandboxes."""
        return len(self._sandboxes)
    
    def total_created(self) -> int:
        """Get total sandboxes created."""
        return self._total_created
    
    async def create_sandbox(
        self,
        name: Optional[str] = None,
        image: str = "boss-hub-sandbox:latest"
    ) -> str:
        """Create a new sandbox container.
        
        Args:
            name: Optional sandbox name
            image: Docker image to use
            
        Returns:
            Sandbox ID
        """
        sandbox_id = name or f"sandbox-{uuid.uuid4().hex[:8]}"
        
        # Create container
        cmd = [
            "docker", "run", "-d",
            "--name", sandbox_id,
            "--network", "none",  # No network access
            "-v", f"{Path.cwd()}/boss-hub:/workspace:ro",
            image,
            "sleep", "3600"  # Keep alive for 1 hour
        ]
        
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            
            if process.returncode != 0:
                raise Exception(f"Failed to create sandbox: {stderr.decode()}")
            
            self._sandboxes[sandbox_id] = {
                "id": sandbox_id,
                "container_id": stdout.decode().strip(),
                "created_at": time.time(),
                "status": "created"
            }
            
            self._total_created += 1
            return sandbox_id
            
        except Exception as e:
            print(f"Error creating sandbox: {e}")
            raise
    
    async def apply_diff(
        self,
        sandbox_id: str,
        target_file: str,
        diff: str
    ) -> bool:
        """Apply a diff to a file in the sandbox.
        
        Args:
            sandbox_id: Sandbox to modify
            target_file: File path relative to workspace
            diff: Unified diff string
            
        Returns:
            True if successful
        """
        if sandbox_id not in self._sandboxes:
            raise ValueError(f"Unknown sandbox: {sandbox_id}")
        
        # Write diff to temp file
        diff_file = Path(f"/tmp/{sandbox_id}.diff")
        diff_file.write_text(diff)
        
        # Apply diff in container
        cmd = [
            "docker", "cp",
            str(diff_file),
            f"{sandbox_id}:/tmp/patch.diff"
        ]
        
        try:
            await self._run_command(cmd)
            
            # Apply patch
            patch_cmd = [
                "docker", "exec", sandbox_id,
                "patch", "-p1", "-d", "/workspace", "-i", "/tmp/patch.diff"
            ]
            await self._run_command(patch_cmd)
            
            self._sandboxes[sandbox_id]["status"] = "patched"
            return True
            
        except Exception as e:
            print(f"Error applying diff: {e}")
            self._sandboxes[sandbox_id]["status"] = "patch_failed"
            return False
        finally:
            diff_file.unlink(missing_ok=True)
    
    async def run_tests(
        self,
        sandbox_id: str,
        test_command: str = "pytest",
        timeout: int = 300
    ) -> Dict[str, Any]:
        """Run tests in the sandbox.
        
        Args:
            sandbox_id: Sandbox to test
            test_command: Test command to run
            timeout: Timeout in seconds
            
        Returns:
            Test results dict
        """
        if sandbox_id not in self._sandboxes:
            raise ValueError(f"Unknown sandbox: {sandbox_id}")
        
        self._sandboxes[sandbox_id]["status"] = "testing"
        
        cmd = [
            "docker", "exec", sandbox_id,
            "bash", "-c", f"cd /workspace && {test_command}"
        ]
        
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout
            )
            
            passed = process.returncode == 0
            
            self._sandboxes[sandbox_id]["status"] = "tested"
            self._sandboxes[sandbox_id]["test_passed"] = passed
            
            return {
                "passed": passed,
                "exit_code": process.returncode,
                "stdout": stdout.decode(),
                "stderr": stderr.decode(),
                "duration": time.time() - self._sandboxes[sandbox_id]["created_at"]
            }
            
        except asyncio.TimeoutError:
            self._sandboxes[sandbox_id]["status"] = "timeout"
            return {
                "passed": False,
                "error": f"Tests timed out after {timeout}s"
            }
        except Exception as e:
            self._sandboxes[sandbox_id]["status"] = "error"
            return {
                "passed": False,
                "error": str(e)
            }
    
    async def deploy(self, sandbox_id: str) -> bool:
        """Deploy changes from sandbox to production.
        
        This performs:
        1. Git commit of changes
        2. Tag release
        3. Service restart
        
        Args:
            sandbox_id: Sandbox to deploy
            
        Returns:
            True if successful
        """
        if sandbox_id not in self._sandboxes:
            raise ValueError(f"Unknown sandbox: {sandbox_id}")
        
        sandbox = self._sandboxes[sandbox_id]
        
        if not sandbox.get("test_passed"):
            raise Exception("Cannot deploy: tests not passed")
        
        # Copy changes from sandbox
        cmd = [
            "docker", "cp",
            f"{sandbox_id}:/workspace/.",
            "./boss-hub/"
        ]
        
        try:
            await self._run_command(cmd)
            
            # Git commit
            git_cmd = ["git", "add", "-A"]
            await self._run_command(git_cmd)
            
            git_cmd = [
                "git", "commit", "-m",
                f"Auto-upgrade from sandbox {sandbox_id}"
            ]
            await self._run_command(git_cmd)
            
            # Tag
            tag = f"upgrade-{int(time.time())}"
            git_cmd = ["git", "tag", tag]
            await self._run_command(git_cmd)
            
            sandbox["status"] = "deployed"
            sandbox["deploy_tag"] = tag
            
            return True
            
        except Exception as e:
            print(f"Deploy error: {e}")
            sandbox["status"] = "deploy_failed"
            return False
    
    async def destroy_sandbox(self, sandbox_id: str) -> bool:
        """Destroy a sandbox container.
        
        Args:
            sandbox_id: Sandbox to destroy
            
        Returns:
            True if successful
        """
        if sandbox_id not in self._sandboxes:
            return True  # Already gone
        
        cmd = ["docker", "rm", "-f", sandbox_id]
        
        try:
            await self._run_command(cmd)
            del self._sandboxes[sandbox_id]
            return True
        except Exception as e:
            print(f"Error destroying sandbox: {e}")
            return False
    
    async def _run_command(self, cmd: List[str]) -> str:
        """Run a command and return output."""
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        
        if process.returncode != 0:
            raise Exception(f"Command failed: {stderr.decode()}")
        
        return stdout.decode()
    
    async def list_sandboxes(self) -> List[Dict[str, Any]]:
        """List all active sandboxes."""
        return list(self._sandboxes.values())
