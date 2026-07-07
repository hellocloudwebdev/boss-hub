"""Claw Runtime - Wrapper for claw-code Rust execution engine."""

import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List
import time
import json


class ClawRuntime:
    """Runtime wrapper for claw-code Rust CLI harness.
    
    claw-code provides:
    - Terminal session management
    - Tool execution (file ops, shell, etc.)
    - Sandbox subprocess execution
    - Low-level agent loop
    """
    
    def __init__(
        self,
        claw_path: str = "codes/claw-code/target/release/claw",
        sandbox: bool = False
    ):
        self.claw_path = Path(claw_path)
        self.sandbox = sandbox
        self._sessions: Dict[str, Dict] = {}
    
    async def execute(
        self,
        prompt: str,
        timeout: int = 60,
        session_id: Optional[str] = None,
        tools: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Execute a prompt through claw-code.
        
        Args:
            prompt: Task prompt
            timeout: Execution timeout
            session_id: Optional session for continuity
            tools: Allowed tools (default: all)
            
        Returns:
            Execution result dict
        """
        start_time = time.time()
        
        cmd = [str(self.claw_path), "prompt", prompt]
        
        if session_id:
            cmd.extend(["--session", session_id])
        
        if tools:
            cmd.extend(["--tools", ",".join(tools)])
        
        if self.sandbox:
            cmd.append("--sandbox")
        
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
            
            return {
                "success": process.returncode == 0,
                "output": stdout.decode(),
                "error": stderr.decode() if process.returncode != 0 else None,
                "duration_ms": (time.time() - start_time) * 1000
            }
            
        except asyncio.TimeoutError:
            return {
                "success": False,
                "error": f"Execution timed out after {timeout}s",
                "duration_ms": (time.time() - start_time) * 1000
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "duration_ms": (time.time() - start_time) * 1000
            }
    
    async def run_in_docker(
        self,
        prompt: str,
        image: str = "claw-sandbox:latest",
        timeout: int = 120
    ) -> Dict[str, Any]:
        """Run claw in a Docker container for isolation.
        
        Args:
            prompt: Task prompt
            image: Docker image to use
            timeout: Execution timeout
            
        Returns:
            Execution result dict
        """
        start_time = time.time()
        
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{Path.cwd()}:/workspace",
            image,
            "claw", "prompt", prompt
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
            
            return {
                "success": process.returncode == 0,
                "output": stdout.decode(),
                "error": stderr.decode() if process.returncode != 0 else None,
                "duration_ms": (time.time() - start_time) * 1000
            }
            
        except asyncio.TimeoutError:
            return {
                "success": False,
                "error": f"Docker execution timed out after {timeout}s",
                "duration_ms": (time.time() - start_time) * 1000
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "duration_ms": (time.time() - start_time) * 1000
            }
    
    async def create_session(self, name: str) -> str:
        """Create a new terminal session.
        
        Args:
            name: Session name
            
        Returns:
            Session ID
        """
        session_id = f"session-{int(time.time())}-{name}"
        
        self._sessions[session_id] = {
            "id": session_id,
            "name": name,
            "created_at": time.time(),
            "history": []
        }
        
        return session_id
    
    async def execute_in_session(
        self,
        session_id: str,
        command: str,
        timeout: int = 30
    ) -> Dict[str, Any]:
        """Execute a command in an existing session.
        
        Args:
            session_id: Session to use
            command: Command to execute
            timeout: Execution timeout
            
        Returns:
            Execution result
        """
        if session_id not in self._sessions:
            return {
                "success": False,
                "error": f"Unknown session: {session_id}"
            }
        
        result = await self.execute(
            prompt=command,
            timeout=timeout,
            session_id=session_id
        )
        
        # Record in session history
        self._sessions[session_id]["history"].append({
            "command": command,
            "result": result,
            "timestamp": time.time()
        })
        
        return result
    
    async def list_sessions(self) -> List[Dict[str, Any]]:
        """List all active sessions."""
        return list(self._sessions.values())
    
    async def close_session(self, session_id: str) -> bool:
        """Close and cleanup a session."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            return True
        return False
    
    async def health_check(self) -> bool:
        """Check if claw binary is available."""
        return self.claw_path.exists()
    
    async def get_tools(self) -> List[str]:
        """Get list of available tools."""
        # Default tools available in claw-code
        return [
            "read_file",
            "write_file",
            "edit_file",
            "delete_file",
            "list_dir",
            "shell_exec",
            "grep",
            "glob",
        ]
    
    async def execute_tool(
        self,
        tool_name: str,
        params: Dict[str, Any],
        timeout: int = 30
    ) -> Dict[str, Any]:
        """Execute a specific tool directly.
        
        Args:
            tool_name: Tool to execute
            params: Tool parameters
            timeout: Execution timeout
            
        Returns:
            Tool execution result
        """
        prompt = f"Execute tool {tool_name} with params: {json.dumps(params)}"
        return await self.execute(prompt, timeout=timeout)
