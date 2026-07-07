"""Structural Memory Client - Interface to graphify knowledge graph."""

import json
from pathlib import Path
from typing import Optional, List, Dict, Any
import subprocess
import asyncio


class StructuralMemoryClient:
    """Client for graphify knowledge graph.
    
    graphify builds a knowledge graph from code using:
    - tree-sitter AST for code structure
    - Claude for semantic extraction
    - NetworkX for graph storage
    - Leiden for community detection
    """
    
    def __init__(self, graph_path: str = "graphify-out/graph.json"):
        self.graph_path = Path(graph_path)
        self._graph: Dict[str, Any] = {}
        self._nodes: Dict[str, Dict] = {}
        self._edges: List[Dict] = []
        self._loaded = False
    
    def is_loaded(self) -> bool:
        """Check if graph is loaded."""
        return self._loaded
    
    async def load(self) -> bool:
        """Load graph from JSON file."""
        if not self.graph_path.exists():
            print(f"Graph file not found: {self.graph_path}")
            return False
        
        try:
            with open(self.graph_path) as f:
                self._graph = json.load(f)
            
            # Index nodes by ID
            self._nodes = {}
            for node in self._graph.get("nodes", []):
                self._nodes[node.get("id", "")] = node
            
            self._edges = self._graph.get("edges", [])
            self._loaded = True
            return True
            
        except Exception as e:
            print(f"Error loading graph: {e}")
            return False
    
    async def query(
        self,
        query: str,
        max_hops: int = 2,
        limit: int = 50
    ) -> Dict[str, Any]:
        """Query the knowledge graph.
        
        Simple keyword-based search. For production, would use
        vector embeddings or graph traversal algorithms.
        """
        if not self._loaded:
            await self.load()
        
        query_lower = query.lower()
        matching_nodes = []
        
        # Find nodes matching query
        for node_id, node in self._nodes.items():
            label = node.get("label", "").lower()
            node_type = node.get("type", "").lower()
            
            if query_lower in label or query_lower in node_type:
                matching_nodes.append(node)
        
        # Limit results
        matching_nodes = matching_nodes[:limit]
        
        # Find edges between matching nodes
        matching_ids = {n.get("id") for n in matching_nodes}
        matching_edges = [
            e for e in self._edges
            if e.get("source") in matching_ids or e.get("target") in matching_ids
        ][:limit * 2]
        
        return {
            "nodes": matching_nodes,
            "edges": matching_edges
        }
    
    async def get_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific node by ID."""
        if not self._loaded:
            await self.load()
        
        return self._nodes.get(node_id)
    
    async def get_neighbors(
        self,
        node_id: str,
        relation: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Get neighbors of a node."""
        if not self._loaded:
            await self.load()
        
        neighbors = []
        
        for edge in self._edges:
            source = edge.get("source")
            target = edge.get("target")
            
            neighbor_id = None
            if source == node_id:
                neighbor_id = target
            elif target == node_id:
                neighbor_id = source
            
            if neighbor_id and neighbor_id in self._nodes:
                if relation is None or edge.get("relation") == relation:
                    neighbors.append({
                        "node": self._nodes[neighbor_id],
                        "edge": edge
                    })
                    
                    if len(neighbors) >= limit:
                        break
        
        return neighbors
    
    async def shortest_path(
        self,
        start_id: str,
        end_id: str
    ) -> Optional[Dict[str, Any]]:
        """Find shortest path between two nodes using BFS."""
        if not self._loaded:
            await self.load()
        
        if start_id not in self._nodes or end_id not in self._nodes:
            return None
        
        # Build adjacency list
        adjacency: Dict[str, List[Dict]] = {n: [] for n in self._nodes}
        for edge in self._edges:
            source = edge.get("source")
            target = edge.get("target")
            if source in adjacency:
                adjacency[source].append({"node": target, "edge": edge})
            if target in adjacency:
                adjacency[target].append({"node": source, "edge": edge})
        
        # BFS
        visited = {start_id}
        queue = [(start_id, [start_id], [])]
        
        while queue:
            current, path, edges = queue.pop(0)
            
            if current == end_id:
                return {"path": path, "edges": edges}
            
            for neighbor in adjacency.get(current, []):
                neighbor_id = neighbor["node"]
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((
                        neighbor_id,
                        path + [neighbor_id],
                        edges + [neighbor["edge"]]
                    ))
        
        return None
    
    async def get_communities(self) -> List[Dict[str, Any]]:
        """Get all communities (clusters) from the graph."""
        if not self._loaded:
            await self.load()
        
        communities = {}
        for node in self._nodes.values():
            community = node.get("community")
            if community:
                if community not in communities:
                    communities[community] = {
                        "id": community,
                        "nodes": [],
                        "size": 0
                    }
                communities[community]["nodes"].append(node.get("id"))
                communities[community]["size"] += 1
        
        return list(communities.values())
    
    async def rebuild(self) -> str:
        """Trigger graph rebuild using graphify CLI."""
        try:
            process = await asyncio.create_subprocess_exec(
                "graphify", ".",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                # Reload graph
                await self.load()
                return "Graph rebuilt successfully"
            else:
                return f"Graph rebuild failed: {stderr.decode()}"
                
        except FileNotFoundError:
            return "graphify CLI not found"
        except Exception as e:
            return f"Error rebuilding graph: {e}"
