"""Clawhip Client - Event notification router."""

import httpx
from typing import Optional, Dict, Any, List
from pydantic import BaseModel
from enum import Enum
import asyncio
import json


class EventType(str, Enum):
    SYSTEM_START = "system_start"
    SYSTEM_STOP = "system_stop"
    SYSTEM_PANIC = "system_panic"
    SYSTEM_RECOVER = "system_recover"
    
    TASK_START = "task_start"
    TASK_COMPLETE = "task_complete"
    TASK_FAIL = "task_fail"
    
    UPGRADE_PROPOSED = "upgrade_proposed"
    UPGRADE_TESTING = "upgrade_testing"
    UPGRADE_APPROVED = "upgrade_approved"
    UPGRADE_DEPLOYED = "upgrade_deployed"
    UPGRADE_FAILED = "upgrade_failed"
    UPGRADE_ROLLBACK = "upgrade_rollback"
    
    MEMORY_WARNING = "memory_warning"
    INVARIANT_VIOLATION = "invariant_violation"
    WORKER_ERROR = "worker_error"
    
    USER_MESSAGE = "user_message"


class EventSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class ClawhipEvent(BaseModel):
    event_type: EventType
    severity: EventSeverity = EventSeverity.INFO
    title: str
    message: str
    source: str = "boss-hub"
    metadata: Optional[Dict[str, Any]] = None
    timestamp: Optional[float] = None


class ClawhipClient:
    """Client for clawhip event notification router.
    
    clawhip routes events to:
    - Discord webhooks
    - Slack webhooks
    - Email notifications
    - Custom endpoints
    """
    
    def __init__(
        self,
        clawhip_url: str = "http://localhost:3000",
        discord_webhook: Optional[str] = None,
        slack_webhook: Optional[str] = None
    ):
        self.clawhip_url = clawhip_url
        self.discord_webhook = discord_webhook
        self.slack_webhook = slack_webhook
        
        self._client = httpx.AsyncClient(timeout=10.0)
    
    async def emit(self, event: ClawhipEvent) -> bool:
        """Emit an event to clawhip router.
        
        Args:
            event: Event to emit
            
        Returns:
            True if successful
        """
        import time
        event.timestamp = event.timestamp or time.time()
        
        # Try clawhip first
        if self.clawhip_url:
            try:
                response = await self._client.post(
                    f"{self.clawhip_url}/events",
                    json=event.dict()
                )
                if response.status_code == 200:
                    return True
            except Exception:
                pass
        
        # Fallback to direct webhooks
        return await self._direct_notify(event)
    
    async def _direct_notify(self, event: ClawhipEvent) -> bool:
        """Send directly to configured webhooks."""
        success = False
        
        # Discord
        if self.discord_webhook:
            try:
                await self._send_discord(event)
                success = True
            except Exception:
                pass
        
        # Slack
        if self.slack_webhook:
            try:
                await self._send_slack(event)
                success = True
            except Exception:
                pass
        
        return success
    
    async def _send_discord(self, event: ClawhipEvent):
        """Send to Discord webhook."""
        color_map = {
            EventSeverity.INFO: 0x3498db,
            EventSeverity.WARNING: 0xf39c12,
            EventSeverity.ERROR: 0xe74c3c,
            EventSeverity.CRITICAL: 0x9b59b6
        }
        
        embed = {
            "title": event.title,
            "description": event.message,
            "color": color_map.get(event.severity, 0x3498db),
            "fields": [
                {
                    "name": "Event",
                    "value": event.event_type.value,
                    "inline": True
                },
                {
                    "name": "Severity",
                    "value": event.severity.value,
                    "inline": True
                },
                {
                    "name": "Source",
                    "value": event.source,
                    "inline": True
                }
            ],
            "timestamp": event.timestamp
        }
        
        if event.metadata:
            embed["fields"].append({
                "name": "Metadata",
                "value": f"```json\n{json.dumps(event.metadata, indent=2)[:1000]}\n```",
                "inline": False
            })
        
        payload = {"embeds": [embed]}
        
        await self._client.post(self.discord_webhook, json=payload)
    
    async def _send_slack(self, event: ClawhipEvent):
        """Send to Slack webhook."""
        color_map = {
            EventSeverity.INFO: "#3498db",
            EventSeverity.WARNING: "#f39c12",
            EventSeverity.ERROR: "#e74c3c",
            EventSeverity.CRITICAL: "#9b59b6"
        }
        
        attachment = {
            "color": color_map.get(event.severity, "#3498db"),
            "title": event.title,
            "text": event.message,
            "fields": [
                {"title": "Event", "value": event.event_type.value, "short": True},
                {"title": "Severity", "value": event.severity.value, "short": True},
                {"title": "Source", "value": event.source, "short": True}
            ],
            "ts": event.timestamp
        }
        
        payload = {"attachments": [attachment]}
        
        await self._client.post(self.slack_webhook, json=payload)
    
    # Convenience methods
    
    async def notify_system_start(self):
        """Notify system started."""
        await self.emit(ClawhipEvent(
            event_type=EventType.SYSTEM_START,
            severity=EventSeverity.INFO,
            title="Boss Hub Started",
            message="System is online and operational"
        ))
    
    async def notify_system_panic(self, reason: str):
        """Notify system panic."""
        await self.emit(ClawhipEvent(
            event_type=EventType.SYSTEM_PANIC,
            severity=EventSeverity.CRITICAL,
            title="🚨 System Panic",
            message=f"Safe mode activated: {reason}"
        ))
    
    async def notify_upgrade_proposed(self, upgrade_id: str, description: str):
        """Notify upgrade proposed."""
        await self.emit(ClawhipEvent(
            event_type=EventType.UPGRADE_PROPOSED,
            severity=EventSeverity.INFO,
            title="Upgrade Proposed",
            message=description,
            metadata={"upgrade_id": upgrade_id}
        ))
    
    async def notify_upgrade_testing(self, upgrade_id: str):
        """Notify upgrade testing."""
        await self.emit(ClawhipEvent(
            event_type=EventType.UPGRADE_TESTING,
            severity=EventSeverity.INFO,
            title="Upgrade Testing",
            message="Running tests in sandbox",
            metadata={"upgrade_id": upgrade_id}
        ))
    
    async def notify_upgrade_approved(self, upgrade_id: str, approver: str):
        """Notify upgrade approved."""
        await self.emit(ClawhipEvent(
            event_type=EventType.UPGRADE_APPROVED,
            severity=EventSeverity.INFO,
            title="Upgrade Approved",
            message=f"Approved by {approver}",
            metadata={"upgrade_id": upgrade_id, "approver": approver}
        ))
    
    async def notify_upgrade_deployed(self, upgrade_id: str):
        """Notify upgrade deployed."""
        await self.emit(ClawhipEvent(
            event_type=EventType.UPGRADE_DEPLOYED,
            severity=EventSeverity.INFO,
            title="✅ Upgrade Deployed",
            message="System updated successfully",
            metadata={"upgrade_id": upgrade_id}
        ))
    
    async def notify_upgrade_failed(self, upgrade_id: str, error: str):
        """Notify upgrade failed."""
        await self.emit(ClawhipEvent(
            event_type=EventType.UPGRADE_FAILED,
            severity=EventSeverity.ERROR,
            title="❌ Upgrade Failed",
            message=error,
            metadata={"upgrade_id": upgrade_id}
        ))
    
    async def notify_invariant_violation(self, invariant: str, violation: str):
        """Notify invariant violation."""
        await self.emit(ClawhipEvent(
            event_type=EventType.INVARIANT_VIOLATION,
            severity=EventSeverity.CRITICAL,
            title="Invariant Violation",
            message=f"{invariant}: {violation}"
        ))
    
    async def notify_worker_error(self, worker: str, error: str):
        """Notify worker error."""
        await self.emit(ClawhipEvent(
            event_type=EventType.WORKER_ERROR,
            severity=EventSeverity.ERROR,
            title="Worker Error",
            message=f"{worker}: {error}",
            metadata={"worker": worker}
        ))
    
    async def close(self):
        """Close HTTP client."""
        await self._client.aclose()
