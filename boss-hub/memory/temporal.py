"""Temporal Memory Client - Interface to claude-mem service."""

import httpx
from typing import Optional, List, Dict, Any
import json


class TemporalMemoryClient:
    """Client for claude-mem temporal memory service.
    
    claude-mem runs on port 37777 and provides:
    - SQLite for structured storage
    - ChromaDB for vector search
    - MCP tools for integration
    """
    
    def __init__(self, base_url: str = "http://localhost:37777"):
        self.base_url = base_url
        self._client = httpx.AsyncClient(timeout=30.0)
    
    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()
    
    async def health(self) -> Dict[str, Any]:
        """Check health status of claude-mem service."""
        try:
            response = await self._client.get(f"{self.base_url}/health")
            return response.json()
        except Exception:
            return {"status": "unhealthy", "connected": False}
    
    async def search(
        self,
        query: str,
        limit: int = 10,
        session_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Search observations using vector similarity.
        
        Args:
            query: Search query string
            limit: Maximum results to return
            session_id: Optional session filter
            
        Returns:
            List of matching observations with relevance scores
        """
        payload = {
            "query": query,
            "limit": limit
        }
        if session_id:
            payload["session_id"] = session_id
        
        try:
            response = await self._client.post(
                f"{self.base_url}/api/search",
                json=payload
            )
            return response.json().get("results", [])
        except Exception as e:
            print(f"Memory search error: {e}")
            return []
    
    async def timeline(
        self,
        limit: int = 50,
        before: Optional[float] = None,
        after: Optional[float] = None,
        type_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get timeline of observations.
        
        Args:
            limit: Maximum entries to return
            before: Unix timestamp for entries before
            after: Unix timestamp for entries after
            type_filter: Filter by observation type
            
        Returns:
            List of timeline entries
        """
        params = {"limit": limit}
        if before:
            params["before"] = before
        if after:
            params["after"] = after
        if type_filter:
            params["type"] = type_filter
        
        try:
            response = await self._client.get(
                f"{self.base_url}/api/timeline",
                params=params
            )
            return response.json().get("entries", [])
        except Exception as e:
            print(f"Timeline error: {e}")
            return []
    
    async def get_observation(self, observation_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific observation by ID."""
        try:
            response = await self._client.get(
                f"{self.base_url}/api/observation/{observation_id}"
            )
            if response.status_code == 404:
                return None
            return response.json()
        except Exception:
            return None
    
    async def add_observation(
        self,
        content: str,
        observation_type: str = "manual",
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """Add a new observation to memory.
        
        Args:
            content: Observation content
            observation_type: Type of observation
            metadata: Optional metadata dict
            
        Returns:
            ID of created observation
        """
        payload = {
            "content": content,
            "type": observation_type,
            "metadata": metadata or {}
        }
        
        try:
            response = await self._client.post(
                f"{self.base_url}/api/observation",
                json=payload
            )
            return response.json().get("id", "")
        except Exception as e:
            print(f"Add observation error: {e}")
            return ""
    
    async def get_conversation(self, conversation_id: str) -> List[Dict[str, Any]]:
        """Get all observations for a conversation."""
        try:
            response = await self._client.get(
                f"{self.base_url}/api/conversation/{conversation_id}"
            )
            return response.json().get("messages", [])
        except Exception:
            return []
    
    async def count(self) -> int:
        """Get total observation count."""
        try:
            response = await self._client.get(f"{self.base_url}/api/stats")
            return response.json().get("total_observations", 0)
        except Exception:
            return 0
