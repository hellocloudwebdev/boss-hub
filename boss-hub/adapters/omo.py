"""OmO Adapter - Wrapper for oh-my-openagent."""

import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional
import time

from .base import BaseAdapter, AdapterCapability, AdapterStatus, ExecutionResult


class OmOAdapter(BaseAdapter):
    """Adapter for oh-my-openagent (OmO) - Primary worker.
    
    OmO capabilities:
    - Multi-model orchestration (Claude, Kimi, GLM, GPT, Gemini)
    - LSP integration (rename, diagnostics)
    - AST-Grep for code search/transform
    - Hashline edits (hash-anchored code modification)
    - IntentGate for task routing
    - Discipline Agents: Sisyphus (orchestrator), Hephaestus (deep work), Prometheus (planner)
    - Skills: playwright, git-master, frontend-ui-ux
    """
    
    def __init__(self, app_state: Any, omo_path: str = "codes/oh-my-openagent"):
        super().__init__(app_state)
        self.omo_path = Path(omo_path)
        
        # OmO has the most capabilities
        self._capabilities = [
            AdapterCapability.CODE_GENERATION,
            AdapterCapability.CODE_REVIEW,
            AdapterCapability.REFACTORING,
            AdapterCapability.TESTING,
            AdapterCapability.BROWSER_AUTOMATION,
            AdapterCapability.FILE_OPERATIONS,
            AdapterCapability.SHELL_EXECUTION,
            AdapterCapability.MULTI_AGENT,
            AdapterCapability.ULTRAWORK,
        ]
    
    async def execute(self, prompt: str, **kwargs) -> ExecutionResult:
        """Execute a task using OmO.
        
        Args:
            prompt: Task prompt
            **kwargs:
                - mode: 'madmax', 'high', 'normal' (default: 'high')
                - agent: 'sisyphus', 'hephaestus', 'prometheus' (default: 'sisyphus')
                - model: Override model selection
                - timeout: Execution timeout (default: 300s)
                
        Returns:
            ExecutionResult
        """
        start_time = time.time()
        self._set_status(AdapterStatus.BUSY)
        
        mode = kwargs.get('mode', 'high')
        agent = kwargs.get('agent', 'sisyphus')
        timeout = kwargs.get('timeout', 300)
        
        try:
            # Prepare context
            context = await self.prepare_context(prompt)
            
            # Build command
            cmd = self._build_command(prompt, mode, agent, kwargs)
            
            # Execute
            result = await self._run_omo(cmd, timeout)
            
            duration_ms = (time.time() - start_time) * 1000
            
            if result['success']:
                self._set_status(AdapterStatus.IDLE)
                return ExecutionResult(
                    success=True,
                    output=result['output'],
                    files_modified=result.get('files_modified', []),
                    tokens_used=result.get('tokens_used'),
                    duration_ms=duration_ms,
                    metadata={'mode': mode, 'agent': agent}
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
    
    def _build_command(self, prompt: str, mode: str, agent: str, kwargs: Dict) -> list:
        """Build OmO CLI command."""
        cmd = ['npx', 'omx']  # OmO uses omx CLI
        
        # Mode flags
        if mode == 'madmax':
            cmd.append('--madmax')
        if mode in ['madmax', 'high']:
            cmd.append('--high')
        
        # Agent selection
        if agent == 'hephaestus':
            cmd.extend(['--agent', 'hephaestus'])
        elif agent == 'prometheus':
            cmd.extend(['--agent', 'prometheus'])
        
        # Model override
        if 'model' in kwargs:
            cmd.extend(['--model', kwargs['model']])
        
        # Prompt
        cmd.extend(['--prompt', prompt])
        
        return cmd
    
    async def _run_omo(self, cmd: list, timeout: int) -> Dict[str, Any]:
        """Run OmO command and capture output."""
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.omo_path)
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
        """Parse modified files from OmO output."""
        files = []
        for line in output.split('\n'):
            if 'modified:' in line.lower() or 'created:' in line.lower():
                parts = line.split()
                if len(parts) > 1:
                    files.append(parts[-1])
        return files
    
    def _parse_tokens(self, output: str) -> Optional[int]:
        """Parse token usage from OmO output."""
        for line in output.split('\n'):
            if 'tokens' in line.lower():
                import re
                match = re.search(r'(\d+)', line)
                if match:
                    return int(match.group(1))
        return None
    
    async def health_check(self) -> bool:
        """Check if OmO is available."""
        try:
            result = subprocess.run(
                ['npx', 'omx', '--version'],
                capture_output=True,
                timeout=10
            )
            return result.returncode == 0
        except Exception:
            return False
    
    async def execute_skill(self, skill_name: str, prompt: str, **kwargs) -> ExecutionResult:
        """Execute a specific OmO skill.
        
        Args:
            skill_name: Skill to invoke (e.g., 'playwright', 'git-master')
            prompt: Task prompt
            **kwargs: Skill-specific parameters
            
        Returns:
            ExecutionResult
        """
        kwargs['skill'] = skill_name
        return await self.execute(prompt, **kwargs)
    
    async def run_lsp_rename(self, file_path: str, old_name: str, new_name: str) -> ExecutionResult:
        """Run LSP rename operation.
        
        Args:
            file_path: File containing the symbol
            old_name: Current symbol name
            new_name: New symbol name
            
        Returns:
            ExecutionResult with renamed files
        """
        prompt = f"Rename symbol '{old_name}' to '{new_name}' in {file_path}"
        return await self.execute(prompt, mode='high', agent='hephaestus')
    
    async def run_ast_grep(self, pattern: str, replacement: Optional[str] = None) -> ExecutionResult:
        """Run AST-Grep search or transform.
        
        Args:
            pattern: AST pattern to search
            replacement: Optional replacement pattern
            
        Returns:
            ExecutionResult
        """
        if replacement:
            prompt = f"Find pattern '{pattern}' and replace with '{replacement}'"
        else:
            prompt = f"Find all occurrences of pattern '{pattern}'"
        
        return await self.execute(prompt, mode='high')
