"""Base Adapter - Abstract interface for worker adapters."""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from pydantic import BaseModel
from enum import Enum


class AdapterStatus(str, Enum):
    IDLE = "idle"
    BUSY = "busy"
    ERROR = "error"
    UNAVAILABLE = "unavailable"


class AdapterCapability(str, Enum):
    CODE_GENERATION = "code_generation"
    CODE_REVIEW = "code_review"
    REFACTORING = "refactoring"
    TESTING = "testing"
    BROWSER_AUTOMATION = "browser_automation"
    FILE_OPERATIONS = "file_operations"
    SHELL_EXECUTION = "shell_execution"
    MULTI_AGENT = "multi_agent"
    ULTRAWORK = "ultrawork"


class ExecutionResult(BaseModel):
    success: bool
    output: str
    error: Optional[str] = None
    files_modified: List[str] = []
    tokens_used: Optional[int] = None
    duration_ms: float
    metadata: Optional[Dict[str, Any]] = None


class BaseAdapter(ABC):
    """Abstract base class for worker adapters.
    
    Each adapter wraps a specific agent harness:
    - OmOAdapter: oh-my-openagent
    - OMCAdapter: oh-my-claudecode
    - OMXAdapter: oh-my-codex
    """
    
    def __init__(self, app_state: Any):
        self.app_state = app_state
        self._status = AdapterStatus.IDLE
        self._capabilities: List[AdapterCapability] = []
    
    @property
    def name(self) -> str:
        """Adapter name."""
        return self.__class__.__name__.replace("Adapter", "").lower()
    
    @property
    def status(self) -> AdapterStatus:
        """Current adapter status."""
        return self._status
    
    @property
    def capabilities(self) -> List[AdapterCapability]:
        """List of adapter capabilities."""
        return self._capabilities
    
    @abstractmethod
    async def execute(self, prompt: str, **kwargs) -> ExecutionResult:
        """Execute a task with this adapter.
        
        Args:
            prompt: Task prompt
            **kwargs: Additional parameters
            
        Returns:
            ExecutionResult with output and metadata
        """
        pass
    
    @abstractmethod
    async def health_check(self) -> bool:
        """Check if the adapter is healthy and available.
        
        Returns:
            True if healthy, False otherwise
        """
        pass
    
    def can_handle(self, capability: AdapterCapability) -> bool:
        """Check if adapter has a specific capability.
        
        Args:
            capability: Capability to check
            
        Returns:
            True if adapter has the capability
        """
        return capability in self._capabilities
    
    async def prepare_context(self, prompt: str) -> Dict[str, Any]:
        """Prepare context for execution.
        
        Gathers relevant memory, graph context, and invariants.
        
        Args:
            prompt: Task prompt
            
        Returns:
            Context dict with memory and graph data
        """
        context = {}
        
        # Get relevant temporal memory
        if hasattr(self.app_state, 'temporal_memory'):
            memory_results = await self.app_state.temporal_memory.search(
                query=prompt,
                limit=5
            )
            context['memory'] = memory_results
        
        # Get relevant graph context
        if hasattr(self.app_state, 'structural_memory'):
            graph_results = await self.app_state.structural_memory.query(
                query=prompt,
                limit=10
            )
            context['graph'] = graph_results
        
        # Get invariants
        if hasattr(self.app_state, 'invariant_checker'):
            context['invariants'] = self.app_state.invariant_checker.get_invariants()
        
        return context
    
    def _set_status(self, status: AdapterStatus):
        """Set adapter status."""
        self._status = status
    
    async def cleanup(self):
        """Cleanup resources after execution."""
        self._set_status(AdapterStatus.IDLE)
