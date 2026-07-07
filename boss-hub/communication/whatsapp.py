"""WhatsApp Gateway - Bidirectional messaging via Twilio/WhatsApp Business API."""

import httpx
from typing import Optional, Dict, Any, Callable
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
import hashlib
import hmac
import asyncio


class WhatsAppMessage(BaseModel):
    from_number: str
    to_number: str
    body: str
    message_id: str
    timestamp: str
    profile_name: Optional[str] = None


class WhatsAppResponse(BaseModel):
    success: bool
    message_id: Optional[str] = None
    error: Optional[str] = None


class WhatsAppGateway:
    """WhatsApp Business API gateway for Boss LLM.
    
    Supports:
    - Receiving messages via webhook
    - Sending responses
    - Media messages (images, documents)
    - Interactive buttons
    """
    
    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        phone_number_id: str,
        verify_token: str,
        boss_hub_url: str = "http://localhost:8000"
    ):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.phone_number_id = phone_number_id
        self.verify_token = verify_token
        self.boss_hub_url = boss_hub_url
        
        self.base_url = f"https://graph.facebook.com/v18.0/{phone_number_id}"
        self._client = httpx.AsyncClient(timeout=30.0)
        
        # Message handlers
        self._handlers: Dict[str, Callable] = {}
    
    def get_router(self) -> APIRouter:
        """Get FastAPI router for webhook endpoints."""
        router = APIRouter(tags=["whatsapp"])
        
        @router.get("/webhook/whatsapp")
        async def verify_webhook(
            hub_mode: str = None,
            hub_challenge: str = None,
            hub_verify_token: str = None
        ):
            """Verify webhook with WhatsApp."""
            if hub_mode == "subscribe" and hub_verify_token == self.verify_token:
                return int(hub_challenge)
            raise HTTPException(status_code=403, detail="Verification failed")
        
        @router.post("/webhook/whatsapp")
        async def receive_message(request: Request):
            """Receive messages from WhatsApp webhook."""
            body = await request.json()
            
            # Parse incoming message
            messages = self._parse_webhook(body)
            
            for msg in messages:
                # Forward to Boss Hub
                asyncio.create_task(self._forward_to_boss(msg))
            
            return {"status": "received"}
        
        return router
    
    def _parse_webhook(self, body: Dict) -> list:
        """Parse WhatsApp webhook payload."""
        messages = []
        
        try:
            entry = body.get("entry", [])
            for e in entry:
                changes = e.get("changes", [])
                for change in changes:
                    value = change.get("value", {})
                    
                    if "messages" in value:
                        for msg in value["messages"]:
                            messages.append(WhatsAppMessage(
                                from_number=msg.get("from", ""),
                                to_number=msg.get("to", ""),
                                body=self._extract_body(msg),
                                message_id=msg.get("id", ""),
                                timestamp=msg.get("timestamp", ""),
                                profile_name=self._get_profile_name(value, msg.get("from", ""))
                            ))
        except Exception as e:
            print(f"Error parsing webhook: {e}")
        
        return messages
    
    def _extract_body(self, msg: Dict) -> str:
        """Extract message body from various message types."""
        msg_type = msg.get("type", "text")
        
        if msg_type == "text":
            return msg.get("text", {}).get("body", "")
        elif msg_type == "image":
            return "[Image received]"
        elif msg_type == "document":
            return f"[Document: {msg.get('document', {}).get('filename', 'unknown')}]"
        elif msg_type == "audio":
            return "[Audio received]"
        elif msg_type == "interactive":
            interactive = msg.get("interactive", {})
            if interactive.get("type") == "button_reply":
                return interactive.get("button_reply", {}).get("title", "")
        
        return "[Unknown message type]"
    
    def _get_profile_name(self, value: Dict, from_number: str) -> Optional[str]:
        """Get profile name from contacts."""
        contacts = value.get("contacts", [])
        for contact in contacts:
            if contact.get("wa_id") == from_number:
                return contact.get("profile", {}).get("name")
        return None
    
    async def _forward_to_boss(self, msg: WhatsAppMessage):
        """Forward message to Boss Hub chat endpoint."""
        try:
            response = await self._client.post(
                f"{self.boss_hub_url}/v1/chat",
                json={
                    "message": msg.body,
                    "conversation_id": f"whatsapp:{msg.from_number}",
                    "metadata": {
                        "source": "whatsapp",
                        "from_number": msg.from_number,
                        "profile_name": msg.profile_name
                    }
                }
            )
            
            if response.status_code == 200:
                result = response.json()
                # Send response back to WhatsApp
                await self.send_message(
                    to_number=msg.from_number,
                    message=result.get("response", "")
                )
        except Exception as e:
            print(f"Error forwarding to Boss: {e}")
    
    async def send_message(
        self,
        to_number: str,
        message: str,
        preview_url: bool = False
    ) -> WhatsAppResponse:
        """Send a text message via WhatsApp.
        
        Args:
            to_number: Recipient phone number
            message: Message text
            preview_url: Whether to show URL previews
            
        Returns:
            WhatsAppResponse
        """
        url = f"{self.base_url}/messages"
        
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_number,
            "type": "text",
            "text": {
                "preview_url": preview_url,
                "body": message[:4096]  # WhatsApp limit
            }
        }
        
        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload
            )
            
            if response.status_code == 200:
                result = response.json()
                return WhatsAppResponse(
                    success=True,
                    message_id=result.get("messages", [{}])[0].get("id")
                )
            else:
                return WhatsAppResponse(
                    success=False,
                    error=response.text
                )
                
        except Exception as e:
            return WhatsAppResponse(success=False, error=str(e))
    
    async def send_image(
        self,
        to_number: str,
        image_url: str,
        caption: Optional[str] = None
    ) -> WhatsAppResponse:
        """Send an image message."""
        url = f"{self.base_url}/messages"
        
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_number,
            "type": "image",
            "image": {
                "link": image_url
            }
        }
        
        if caption:
            payload["image"]["caption"] = caption[:1024]
        
        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload
            )
            
            if response.status_code == 200:
                result = response.json()
                return WhatsAppResponse(
                    success=True,
                    message_id=result.get("messages", [{}])[0].get("id")
                )
            else:
                return WhatsAppResponse(
                    success=False,
                    error=response.text
                )
                
        except Exception as e:
            return WhatsAppResponse(success=False, error=str(e))
    
    async def send_buttons(
        self,
        to_number: str,
        body: str,
        buttons: list
    ) -> WhatsAppResponse:
        """Send interactive button message.
        
        Args:
            to_number: Recipient phone number
            body: Message body text
            buttons: List of button dicts with 'id' and 'title'
            
        Returns:
            WhatsAppResponse
        """
        url = f"{self.base_url}/messages"
        
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_number,
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": body[:1024]},
                "action": {
                    "buttons": [
                        {
                            "type": "reply",
                            "reply": {
                                "id": btn["id"],
                                "title": btn["title"][:20]
                            }
                        }
                        for btn in buttons[:3]  # Max 3 buttons
                    ]
                }
            }
        }
        
        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload
            )
            
            if response.status_code == 200:
                result = response.json()
                return WhatsAppResponse(
                    success=True,
                    message_id=result.get("messages", [{}])[0].get("id")
                )
            else:
                return WhatsAppResponse(
                    success=False,
                    error=response.text
                )
                
        except Exception as e:
            return WhatsAppResponse(success=False, error=str(e))
    
    async def mark_read(self, message_id: str) -> bool:
        """Mark a message as read."""
        url = f"{self.base_url}/messages"
        
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id
        }
        
        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload
            )
            return response.status_code == 200
        except Exception:
            return False
    
    async def close(self):
        """Close HTTP client."""
        await self._client.aclose()
