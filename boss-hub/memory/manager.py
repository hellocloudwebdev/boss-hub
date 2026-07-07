"""Memory Manager - Unified orchestrator for all memory layers."""

from typing import Dict, Any, Optional, List
import asyncio
from dataclasses import dataclass
from enum import Enum

from .temporal import TemporalMemoryClient
from .structural import StructuralMemoryClient
from .declarative import DeclarativeMemoryClient


class MemoryLayer(str, Enum):
    TEMPORAL = "temporal"       # claude-mem
    STRUCTURAL = "structural"   # graphify
    DECLARATIVE = "declarative" # cavekit


@dataclass
class MemoryContext:
    """Aggregated memory context for a request."""
    temporal: List[Dict[str, Any]]
    structural: Dict[str, Any]
    declarative: Dict[str, Any]
    invariants: List[str]
    goals: List[str]
    constraints: List[str]


class MemoryManager:
    """Orchestrates all memory layers with intelligent prefetching.
    
    Prefetch strategy:
    1. Temporal: Search for relevant past observations
    2. Structural: Query knowledge graph for code context
    3. Declarative: Load invariants, goals, constraints
    """
    
    def __init__(
        self,
        temporal: TemporalMemoryClient,
        structural: StructuralMemoryClient,
        declarative: DeclarativeMemoryClient
    ):
        self.temporal = temporal
        self.structural = structural
        self.declarative = declarative
        self._cache: Dict[str, Any] = {}
        self._enabled = True
    
    async def prefetch(self, query: str) -> MemoryContext:
        """Prefetch all relevant memory for a query.
        
        Args:
            query: User query or task prompt
            
        Returns:
            MemoryContext with all layers populated
        """
        if not self._enabled:
            return MemoryContext(
                temporal=[], structural={}, declarative={},
                invariants=[], goals=[], constraints=[]
            )
        
        # Fetch all layers in parallel
        results = await asyncio.gather(
            self._fetch_temporal(query),
            self._fetch_structural(query),
            self._fetch_declarative(),
            return_exceptions=True
        )
        
        temporal = results[0] if not isinstance(results[0], Exception) else []
        structural = results[1] if not isinstance(results[1], Exception) else {}
        declarative = results[2] if not isinstance(results[2], Exception) else {}
        
        return MemoryContext(
            temporal=temporal,
            structural=structural,
            declarative=declarative,
            invariants=declarative.get("invariants", []),
            goals=declarative.get("goals", []),
            constraints=declarative.get("constraints", [])
        )
    
    async def _fetch_temporal(self, query: str) -> List[Dict[str, Any]]:
        """Fetch relevant temporal memory."""
        try:
            return await self.temporal.search(query, limit=10)
        except Exception as e:
            print(f"Temporal memory fetch error: {e}")
            return []
    
    async def _fetch_structural(self, query: str) -> Dict[str, Any]:
        """Fetch structural memory context."""
        try:
            return await self.structural.query(query, limit=20)
        except Exception as e:
            print(f"Structural memory fetch error: {e}")
            return {}
    
    async def _fetch_declarative(self) -> Dict[str, Any]:
        """Fetch declarative memory (invariants, goals)."""
        try:
            if not self.declarative.is_loaded():
                await self.declarative.load()
            
            return {
                "invariants": self.declarative.get_invariants(),
                "goals": self.declarative.get_goals(),
                "constraints": self.declarative.get_constraints(),
                "interfaces": self.declarative.get_interfaces(),
                "tasks": self.declarative.get_tasks(),
                "bugs": self.declarative.get_bugs()
            }
        except Exception as e:
            print(f"Declarative memory fetch error: {e}")
            return {}
    
    async def record_observation(
        self,
        content: str,
        observation_type: str = "interaction",
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """Record an observation to temporal memory.
        
        Args:
            content: Observation content
            observation_type: Type of observation
            metadata: Optional metadata
            
        Returns:
            Observation ID
        """
        try:
            return await self.temporal.add_observation(
                content=content,
                observation_type=observation_type,
                metadata=metadata or {}
            )
        except Exception as e:
            print(f"Record observation error: {e}")
            return ""
    
    async def record_task_result(
        self,
        task_id: str,
        result: Dict[str, Any]
    ) -> str:
        """Record task completion to temporal memory."""
        content = f"Task {task_id}: {result.get('status', 'unknown')}"
        return await self.record_observation(
            content=content,
            observation_type="task_result",
            metadata={"task_id": task_id, "result": result}
        )
    
    async def record_error(
        self,
        error: str,
        context: Optional[Dict[str, Any]] = None
    ) -> str:
        """Record an error to temporal memory for learning."""
        return await self.record_observation(
            content=f"Error: {error}",
            observation_type="error",
            metadata=context or {}
        )
    
    async def get_relevant_invariants(self, diff: str) -> List[str]:
        """Get invariants relevant to a code diff."""
        invariants = self.declarative.get_invariants()
        
        # Simple keyword matching
        relevant = []
        diff_lower = diff.lower()
        
        for inv in invariants:
            inv_lower = inv.lower()
            # Check if diff touches topics mentioned in invariant
            keywords = [
                "memory", "sandbox", "test", "deploy",
                "delete", "security", "auth", "api"
            ]
            for kw in keywords:
                if kw in inv_lower and kw in diff_lower:
                    relevant.append(inv)
                    break
        
        return relevant
    
    async def health(self) -> Dict[str, Any]:
        """Check health of all memory layers."""
        temporal_health = await self.temporal.health()
        structural_loaded = self.structural.is_loaded()
        declarative_loaded = self.declarative.is_loaded()
        
        return {
            "temporal": temporal_health.get("status", "unknown"),
            "structural": "loaded" if structural_loaded else "not_loaded",
            "declarative": "loaded" if declarative_loaded else "not_loaded",
            "overall": "healthy" if all([
                temporal_health.get("status") == "healthy" or temporal_health.get("connected") is False,
                structural_loaded,
                declarative_loaded
            ]) else "degraded"
        }
    
    def disable(self):
        """Disable memory prefetching (safe mode)."""
        self._enabled = False
    
    def enable(self):
        """Enable memory prefetching."""
        self._enabled = True
