"""OMX Adapter - Wrapper for oh-my-codex."""

import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional
import time

from .base import BaseAdapter, AdapterCapability, AdapterStatus, ExecutionResult


class OMXAdapter(BaseAdapter):
    """Adapter for oh-my-codex (OMX) - Tertiary worker.
    
    OMX capabilities:
    - Codex CLI workflows
    - Deep interview mode
    - Ralph loop
    - Team mode
    - Specialist roles
    - Durable state management
    """
    
    def __init__(self, app_state: Any, omx_path: str = "codes/oh-my-codex"):
        super().__init__(app_state)
        self.omx_path = Path(omx_path)
        
        self._capabilities = [
            AdapterCapability.CODE_GENERATION,
            AdapterCapability.CODE_REVIEW,
            AdapterCapability.TESTING,
            AdapterCapability.FILE_OPERATIONS,
            AdapterCapability.MULTI_AGENT,
        ]
    
    async def execute(self, prompt: str, **kwargs) -> ExecutionResult:
        """Execute a task using OMX.
        
        Args:
            prompt: Task prompt
            **kwargs:
                - mode: 'deep-interview', 'ralph', 'team' (default: 'deep-interview')
                - timeout: Execution timeout (default: 300s)
                
        Returns:
            ExecutionResult
        """
        start_time = time.time()
        self._set_status(AdapterStatus.BUSY)
        
        mode = kwargs.get('mode', 'deep-interview')
        timeout = kwargs.get('timeout', 300)
        
        try:
            context = await self.prepare_context(prompt)
            cmd = self._build_command(prompt, mode, kwargs)
            result = await self._run_omx(cmd, timeout)
            
            duration_ms = (time.time() - start_time) * 1000
            
            if result['success']:
                self._set_status(AdapterStatus.IDLE)
                return ExecutionResult(
                    success=True,
                    output=result['output'],
                    files_modified=result.get('files_modified', []),
                    tokens_used=result.get('tokens_used'),
                    duration_ms=duration_ms,
                    metadata={'mode': mode}
                )
            else:
                self._set_status(AdapterStatus.ERROR)
                return ExecutionResult(
                    success=False,
                    output=result.get('output', ''),
                    error=result.get('error', 'Unknown error'),
                    duration_ms=duration_ms
                )
                
        except asyncio.TimeoutError:
            self._set_status(AdapterStatus.ERROR)
            return ExecutionResult(
                success=False,
                output='',
                error=f"Execution timed out after {timeout}s",
                duration_ms=(time.time() - start_time) * 1000
            )
        except Exception as e:
            self._set_status(AdapterStatus.ERROR)
            return ExecutionResult(
                success=False,
                output='',
                error=str(e),
                duration_ms=(time.time() - start_time) * 1000
            )
    
    def _build_command(self, prompt: str, mode: str, kwargs: Dict) -> list:
        """Build OMX CLI command."""
        cmd = ['npx', 'omx']
        
        if mode == 'deep-interview':
            cmd.append('$deep-interview')
        elif mode == 'ralph':
            cmd.append('$ralph')
        elif mode == 'team':
            cmd.append('$team')
        
        cmd.extend(['--prompt', prompt])
        
        return cmd
    
    async def _run_omx(self, cmd: list, timeout: int) -> Dict[str, Any]:
        """Run OMX command and capture output."""
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.omx_path)
            )
            
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=timeout
            )
            
            output = stdout.decode()
            error_output = stderr.decode()
            
            return {
                'success': process.returncode == 0,
                'output': output,
                'error': error_output if process.returncode != 0 else None,
                'files_modified': self._parse_modified_files(output),
                'tokens_used': self._parse_tokens(output)
            }
            
        except Exception as e:
            return {
                'success': False,
                'output': '',
                'error': str(e)
            }
    
    def _parse_modified_files(self, output: str) -> list:
        """Parse modified files from OMX output."""
        files = []
        for line in output.split('\n'):
            if 'modified:' in line.lower() or 'created:' in line.lower():
                parts = line.split()
                if len(parts) > 1:
                    files.append(parts[-1])
        return files
    
    def _parse_tokens(self, output: str) -> Optional[int]:
        """Parse token usage from OMX output."""
        import re
        for line in output.split('\n'):
            if 'tokens' in line.lower():
                match = re.search(r'(\d+)', line)
                if match:
                    return int(match.group(1))
        return None
    
    async def health_check(self) -> bool:
        """Check if OMX is available."""
        try:
            result = subprocess.run(
                ['npx', 'omx', '--version'],
                capture_output=True,
                timeout=10
            )
            return result.returncode == 0
        except Exception:
            return False
    
    async def run_deep_interview(self, topic: str) -> ExecutionResult:
        """Run deep interview on a topic.
        
        Args:
            topic: Topic to interview about
            
        Returns:
            ExecutionResult
        """
        return await self.execute(
            f"Deep interview on: {topic}",
            mode='deep-interview'
        )
    
    async def run_ralph(self, task: str, max_loops: int = 5) -> ExecutionResult:
        """Run Ralph loop.
        
        Args:
            task: Task to complete
            max_loops: Maximum loop iterations
            
        Returns:
            ExecutionResult
        """
        return await self.execute(
            task,
            mode='ralph',
            max_loops=max_loops
        )
