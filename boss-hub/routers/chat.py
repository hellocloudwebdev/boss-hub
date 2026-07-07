"""Chat router - Main chat endpoint for Boss LLM."""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from enum import Enum
import time
from events.websocket import event_bus

router = APIRouter()


class IntentCategory(str, Enum):
    CODING = "coding"
    SYSTEM_UPGRADE = "system_upgrade"
    STATUS_QUERY = "status_query"
    MEMORY_SEARCH = "memory_search"
    SKILL_INSTALL = "skill_install"
    BROWSER_TASK = "browser_task"
    COMMUNICATION = "communication"
    UNKNOWN = "unknown"


class ChatMessage(BaseModel):
    role: str
    content: str
    timestamp: Optional[float] = None


class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    history: Optional[List[ChatMessage]] = []
    metadata: Optional[Dict[str, Any]] = None


class ChatResponse(BaseModel):
    response: str
    intent: IntentCategory
    model_used: str
    conversation_id: str
    processing_time_ms: float
    memory_context: Optional[Dict[str, Any]] = None


class IntentClassifier:
    """Lightweight intent classification using keyword matching and patterns.
    
    For production, this would use a small model (Haiku) via API.
    """
    
    PATTERNS = {
        IntentCategory.CODING: [
            "write code", "fix bug", "refactor", "implement", "create function",
            "add feature", "debug", "error", "exception", "test", "build",
            "compile", "lint", "type error", "syntax"
        ],
        IntentCategory.SYSTEM_UPGRADE: [
            "upgrade yourself", "modify your code", "self improve", "change your",
            "update boss hub", "modify boss", "sandbox", "deploy"
        ],
        IntentCategory.STATUS_QUERY: [
            "status", "health", "how are you", "what's happening", "show me",
            "what is", "tell me about", "current state", "system state"
        ],
        IntentCategory.MEMORY_SEARCH: [
            "remember", "recall", "search memory", "find in memory", "previous",
            "last time", "history", "what did we"
        ],
        IntentCategory.SKILL_INSTALL: [
            "install skill", "add skill", "new skill", "download skill",
            "search skills", "find skill", "skillx"
        ],
        IntentCategory.BROWSER_TASK: [
            "browse", "scrape", "website", "web page", "click", "screenshot",
            "open url", "navigate", "fill form", "playwright"
        ],
        IntentCategory.COMMUNICATION: [
            "send message", "notify", "whatsapp", "telegram", "discord",
            "email", "slack", "alert"
        ],
    }
    
    def classify(self, message: str) -> IntentCategory:
        """Classify message intent based on keyword patterns."""
        message_lower = message.lower()
        
        scores = {}
        for category, patterns in self.PATTERNS.items():
            score = sum(1 for p in patterns if p in message_lower)
            if score > 0:
                scores[category] = score
        
        if scores:
            return max(scores, key=scores.get)
        return IntentCategory.UNKNOWN


@router.post("/chat", response_model=ChatResponse)
async def chat(request: Request, chat_request: ChatRequest):
    """Main chat endpoint - processes message and returns response."""
    start_time = time.time()
    
    # Get services from app state
    model_router = request.app.state.model_router
    temporal_memory = request.app.state.temporal_memory
    structural_memory = request.app.state.structural_memory
    system_state = request.app.state.system_state
    
    # Check if in safe mode
    if system_state.value == "safe_mode":
        raise HTTPException(
            status_code=503,
            detail="System in safe mode. Only status queries allowed."
        )
    
    # Classify intent
    classifier = IntentClassifier()
    intent = classifier.classify(chat_request.message)
    
    # Prefetch memory context based on intent
    memory_context = None
    if intent in [IntentCategory.CODING, IntentCategory.SYSTEM_UPGRADE]:
        # Get relevant code context from graphify
        memory_context = {
            "structural": await structural_memory.query(chat_request.message),
        }
    
    if intent == IntentCategory.MEMORY_SEARCH:
        # Search temporal memory
        memory_context = {
            "temporal": await temporal_memory.search(chat_request.message)
        }
    
    # Route to appropriate handler based on intent
    # For now, return a placeholder - actual routing to workers comes later
    model = model_router.get_model()
    
    processing_time = (time.time() - start_time) * 1000
    
    response = ChatResponse(
        response=f"[Intent: {intent.value}] Processing: {chat_request.message}",
        intent=intent,
        model_used=model.id,
        conversation_id=chat_request.conversation_id or "new",
        processing_time_ms=processing_time,
        memory_context=memory_context
    )
    
    # Broadcast to WebSocket clients
    await event_bus.broadcast("chat_message", {
        "conversation_id": response.conversation_id,
        "intent": response.intent.value,
        "model": response.model_used,
        "processing_time_ms": response.processing_time_ms,
        "timestamp": time.time()
    })
    
    return response


@router.get("/chat/history/{conversation_id}")
async def get_history(conversation_id: str, request: Request):
    """Get conversation history from temporal memory."""
    temporal_memory = request.app.state.temporal_memory
    history = await temporal_memory.get_conversation(conversation_id)
    return {"conversation_id": conversation_id, "history": history}
