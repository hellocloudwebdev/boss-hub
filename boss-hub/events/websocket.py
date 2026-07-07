"""WebSocket event bus for real-time updates."""

from fastapi import WebSocket, WebSocketDisconnect
from typing import Dict, List, Set
import json
import asyncio


class EventBus:
    """Central event bus broadcasting to all connected WebSocket clients.
    
    Used for:
    - Real-time task progress
    - System status updates
    - Upgrade pipeline notifications
    - Chat streaming
    """
    
    def __init__(self):
        self._clients: Set[WebSocket] = set()
        self._lock = asyncio.Lock()
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
    
    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self._clients.discard(websocket)
    
    async def broadcast(self, event: str, payload: dict):
        """Broadcast event to all connected clients."""
        message = json.dumps({"event": event, "payload": payload})
        
        disconnected = set()
        async with self._lock:
            for client in self._clients:
                try:
                    await client.send_text(message)
                except Exception:
                    disconnected.add(client)
            
            for client in disconnected:
                self._clients.discard(client)
    
    async def send_to(self, websocket: WebSocket, event: str, payload: dict):
        """Send event to a specific client."""
        message = json.dumps({"event": event, "payload": payload})
        await websocket.send_text(message)


# Singleton instance
event_bus = EventBus()
