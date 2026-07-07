"""Graph router - Access to structural memory (graphify)."""

from fastapi import APIRouter, Request, Query
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

router = APIRouter()


class GraphNode(BaseModel):
    id: str
    label: str
    type: str
    community: Optional[str] = None
    degree: int = 0
    source_file: Optional[str] = None


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    confidence: float = 1.0
    tag: str = "EXTRACTED"  # EXTRACTED, INFERRED, AMBIGUOUS


class GraphQueryResult(BaseModel):
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    query: str
    total_nodes: int
    total_edges: int


class GraphPath(BaseModel):
    start: str
    end: str
    path: List[str]
    edges: List[GraphEdge]
    length: int


@router.get("/graph/query", response_model=GraphQueryResult)
async def query_graph(
    request: Request,
    q: str = Query(..., description="Graph query"),
    max_hops: int = Query(2, ge=1, le=5),
    limit: int = Query(50, ge=1, le=200)
):
    """Query the knowledge graph for relevant nodes and edges."""
    structural_memory = request.app.state.structural_memory
    
    result = await structural_memory.query(
        query=q,
        max_hops=max_hops,
        limit=limit
    )
    
    return GraphQueryResult(
        nodes=[
            GraphNode(
                id=n.get("id", str(i)),
                label=n.get("label", ""),
                type=n.get("type", "unknown"),
                community=n.get("community"),
                degree=n.get("degree", 0),
                source_file=n.get("source_file")
            )
            for i, n in enumerate(result.get("nodes", []))
        ],
        edges=[
            GraphEdge(
                source=e.get("source", ""),
                target=e.get("target", ""),
                relation=e.get("relation", ""),
                confidence=e.get("confidence", 1.0),
                tag=e.get("tag", "EXTRACTED")
            )
            for e in result.get("edges", [])
        ],
        query=q,
        total_nodes=len(result.get("nodes", [])),
        total_edges=len(result.get("edges", []))
    )


@router.get("/graph/node/{node_id}", response_model=GraphNode)
async def get_node(node_id: str, request: Request):
    """Get a specific node from the knowledge graph."""
    structural_memory = request.app.state.structural_memory
    node = await structural_memory.get_node(node_id)
    
    if not node:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Node not found")
    
    return GraphNode(
        id=node.get("id", node_id),
        label=node.get("label", ""),
        type=node.get("type", "unknown"),
        community=node.get("community"),
        degree=node.get("degree", 0),
        source_file=node.get("source_file")
    )


@router.get("/graph/path", response_model=GraphPath)
async def find_path(
    request: Request,
    start: str = Query(..., description="Start node ID"),
    end: str = Query(..., description="End node ID")
):
    """Find shortest path between two nodes."""
    structural_memory = request.app.state.structural_memory
    
    result = await structural_memory.shortest_path(start, end)
    
    if not result:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="No path found")
    
    return GraphPath(
        start=start,
        end=end,
        path=result.get("path", []),
        edges=[
            GraphEdge(
                source=e.get("source", ""),
                target=e.get("target", ""),
                relation=e.get("relation", ""),
                confidence=e.get("confidence", 1.0),
                tag=e.get("tag", "EXTRACTED")
            )
            for e in result.get("edges", [])
        ],
        length=len(result.get("path", [])) - 1
    )


@router.get("/graph/neighbors/{node_id}")
async def get_neighbors(
    node_id: str,
    request: Request,
    relation: Optional[str] = None,
    limit: int = 20
):
    """Get neighbors of a node, optionally filtered by relation type."""
    structural_memory = request.app.state.structural_memory
    
    neighbors = await structural_memory.get_neighbors(
        node_id=node_id,
        relation=relation,
        limit=limit
    )
    
    return {"node_id": node_id, "neighbors": neighbors}


@router.get("/graph/communities")
async def get_communities(request: Request):
    """Get all communities (clusters) in the knowledge graph."""
    structural_memory = request.app.state.structural_memory
    communities = await structural_memory.get_communities()
    
    return {"communities": communities}


@router.post("/graph/rebuild")
async def rebuild_graph(request: Request):
    """Trigger graph rebuild from source files."""
    structural_memory = request.app.state.structural_memory
    
    # This would run graphify CLI
    result = await structural_memory.rebuild()
    
    return {"status": "rebuilding", "message": result}
