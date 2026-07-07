"""OMC Adapter - Wrapper for oh-my-claudecode."""

import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional
import time

from .base import BaseAdapter, AdapterCapability, AdapterStatus, ExecutionResult


class OMCAdapter(BaseAdapter):
    """Adapter for oh-my-claudecode (OMC) - Secondary worker.
    
    OMC capabilities:
    - Claude Code orchestration
    - Team mode (multi-agent)
    - Autopilot mode
    - Ralph loop
    - Ultrawork mode
    - Custom skills
    - OpenClaw integration
    """
    
    def __init__(self, app_state: Any, omc_path: str = "codes/oh-my-claudecode"):
        super().__init__(app_state)
        self.omc_path = Path(omc_path)
        
        self._capabilities = [
            AdapterCapability.CODE_GENERATION,
            AdapterCapability.CODE_REVIEW,
            AdapterCapability.TESTING,
            AdapterCapability.FILE_OPERATIONS,
            AdapterCapability.MULTI_AGENT,
            AdapterCapability.ULTRAWORK,
        ]
    
    async def execute(self, prompt: str, **kwargs) -> ExecutionResult:
        """Execute a task using OMC.
        
        Args:
            prompt: Task prompt
            **kwargs:
                - mode: 'team', 'autopilot', 'ralph', 'ultrawork' (default: 'team')
                - timeout: Execution timeout (default: 300s)
                
        Returns:
            ExecutionResult
        """
        start_time = time.time()
        self._set_status(AdapterStatus.BUSY)
        
        mode = kwargs.get('mode', 'team')
        timeout = kwargs.get('timeout', 300)
        
        try:
            context = await self.prepare_context(prompt)
            cmd = self._build_command(prompt, mode, kwargs)
            result = await self._run_omc(cmd, timeout)
            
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
        """Build OMC CLI command."""
        cmd = ['npx', 'omc']
        
        if mode == 'team':
            cmd.append('team')
        elif mode == 'autopilot':
            cmd.append('autopilot')
        elif mode == 'ralph':
            cmd.append('ralph')
        elif mode == 'ultrawork':
            cmd.append('ultrawork')
        
        cmd.extend(['--prompt', prompt])
        
        return cmd
    
    async def _run_omc(self, cmd: list, timeout: int) -> Dict[str, Any]:
        """Run OMC command and capture output."""
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.omc_path)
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
        """Parse modified files from OMC output."""
        files = []
        for line in output.split('\n'):
            if 'modified:' in line.lower() or 'created:' in line.lower():
                parts = line.split()
                if len(parts) > 1:
                    files.append(parts[-1])
        return files
    
    def _parse_tokens(self, output: str) -> Optional[int]:
        """Parse token usage from OMC output."""
        import re
        for line in output.split('\n'):
            if 'tokens' in line.lower():
                match = re.search(r'(\d+)', line)
                if match:
                    return int(match.group(1))
        return None
    
    async def health_check(self) -> bool:
        """Check if OMC is available."""
        try:
            result = subprocess.run(
                ['npx', 'omc', '--version'],
                capture_output=True,
                timeout=10
            )
            return result.returncode == 0
        except Exception:
            return False
    
    async def run_team(self, prompt: str, agents: Optional[list] = None) -> ExecutionResult:
        """Run in team mode with multiple agents.
        
        Args:
            prompt: Task prompt
            agents: List of agent names to involve
            
        Returns:
            ExecutionResult
        """
        kwargs = {'mode': 'team'}
        if agents:
            kwargs['agents'] = agents
        return await self.execute(prompt, **kwargs)
    
    async def run_autopilot(self, goal: str, max_iterations: int = 10) -> ExecutionResult:
        """Run in autopilot mode toward a goal.
        
        Args:
            goal: Goal to achieve
            max_iterations: Maximum iterations
            
        Returns:
            ExecutionResult
        """
        return await self.execute(
            f"Autopilot goal: {goal}",
            mode='autopilot',
            max_iterations=max_iterations
        )
