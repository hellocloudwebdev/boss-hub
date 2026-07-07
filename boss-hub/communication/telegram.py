"""Telegram Gateway - Bot API integration."""

import httpx
from typing import Optional, Dict, Any, List, Callable
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
import asyncio


class TelegramUser(BaseModel):
    id: int
    is_bot: bool
    first_name: str
    last_name: Optional[str] = None
    username: Optional[str] = None


class TelegramChat(BaseModel):
    id: int
    type: str  # private, group, supergroup, channel
    title: Optional[str] = None
    username: Optional[str] = None


class TelegramMessage(BaseModel):
    message_id: int
    from_user: Optional[TelegramUser] = None
    chat: TelegramChat
    text: Optional[str] = None
    date: int


class TelegramUpdate(BaseModel):
    update_id: int
    message: Optional[TelegramMessage] = None
    edited_message: Optional[TelegramMessage] = None
    callback_query: Optional[Dict] = None


class TelegramResponse(BaseModel):
    success: bool
    message_id: Optional[int] = None
    error: Optional[str] = None


class TelegramGateway:
    """Telegram Bot API gateway for Boss LLM.
    
    Supports:
    - Receiving messages via webhook
    - Sending text, images, documents
    - Inline keyboards
    - Commands (/panic, /status, etc.)
    """
    
    def __init__(
        self,
        bot_token: str,
        boss_hub_url: str = "http://localhost:8000"
    ):
        self.bot_token = bot_token
        self.boss_hub_url = boss_hub_url
        
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self._client = httpx.AsyncClient(timeout=30.0)
        
        # Command handlers
        self._commands: Dict[str, Callable] = {}
    
    def get_router(self) -> APIRouter:
        """Get FastAPI router for webhook endpoints."""
        router = APIRouter(tags=["telegram"])
        
        @router.post("/webhook/telegram")
        async def receive_update(request: Request):
            """Receive updates from Telegram webhook."""
            body = await request.json()
            update = TelegramUpdate(**body)
            
            # Handle message
            if update.message:
                asyncio.create_task(self._handle_message(update.message))
            
            # Handle callback query
            if update.callback_query:
                asyncio.create_task(self._handle_callback(update.callback_query))
            
            return {"status": "ok"}
        
        return router
    
    async def _handle_message(self, message: TelegramMessage):
        """Handle incoming message."""
        if not message.text:
            return
        
        # Check for commands
        if message.text.startswith("/"):
            await self._handle_command(message)
            return
        
        # Forward to Boss Hub
        try:
            response = await self._client.post(
                f"{self.boss_hub_url}/v1/chat",
                json={
                    "message": message.text,
                    "conversation_id": f"telegram:{message.chat.id}",
                    "metadata": {
                        "source": "telegram",
                        "chat_id": message.chat.id,
                        "user_id": message.from_user.id if message.from_user else None,
                        "username": message.from_user.username if message.from_user else None
                    }
                }
            )
            
            if response.status_code == 200:
                result = response.json()
                await self.send_message(
                    chat_id=message.chat.id,
                    text=result.get("response", "")
                )
        except Exception as e:
            print(f"Error forwarding to Boss: {e}")
    
    async def _handle_command(self, message: TelegramMessage):
        """Handle bot commands."""
        text = message.text.lower()
        chat_id = message.chat.id
        
        if text.startswith("/panic"):
            # Trigger safe mode
            await self._client.post(
                f"{self.boss_hub_url}/admin/panic",
                json={"reason": "Triggered via Telegram", "notify_channels": True}
            )
            await self.send_message(
                chat_id=chat_id,
                text="🚨 Safe mode activated. Only status queries allowed."
            )
        
        elif text.startswith("/status"):
            # Get system status
            response = await self._client.get(f"{self.boss_hub_url}/status")
            if response.status_code == 200:
                status = response.json()
                text = (
                    f"📊 **System Status**\n"
                    f"State: {status.get('state', 'unknown')}\n"
                    f"Model: {status.get('active_model', 'unknown')}\n"
                    f"Tier: {status.get('model_tier', 'unknown')}\n"
                    f"Invariants: {status.get('invariants', 0)}"
                )
                await self.send_message(chat_id=chat_id, text=text)
        
        elif text.startswith("/health"):
            response = await self._client.get(f"{self.boss_hub_url}/health")
            if response.status_code == 200:
                health = response.json()
                await self.send_message(
                    chat_id=chat_id,
                    text=f"✅ Status: {health.get('status', 'unknown')}"
                )
        
        elif text.startswith("/recover"):
            response = await self._client.post(f"{self.boss_hub_url}/admin/recover")
            if response.status_code == 200:
                await self.send_message(
                    chat_id=chat_id,
                    text="✅ System recovered. Operational."
                )
        
        elif text.startswith("/help"):
            help_text = (
                "🤖 **Boss LLM Commands**\n\n"
                "/status - System status\n"
                "/health - Health check\n"
                "/panic - Emergency safe mode\n"
                "/recover - Exit safe mode\n"
                "/help - This message"
            )
            await self.send_message(chat_id=chat_id, text=help_text)
    
    async def _handle_callback(self, callback: Dict):
        """Handle inline keyboard callbacks."""
        callback_id = callback.get("id")
        data = callback.get("data")
        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        
        # Answer callback
        await self.answer_callback(callback_id, "Processing...")
        
        # Process callback data
        if data == "approve_upgrade":
            # Would handle upgrade approval
            pass
        elif data == "reject_upgrade":
            # Would handle upgrade rejection
            pass
    
    async def send_message(
        self,
        chat_id: int,
        text: str,
        parse_mode: str = "Markdown",
        reply_markup: Optional[Dict] = None
    ) -> TelegramResponse:
        """Send a text message.
        
        Args:
            chat_id: Target chat ID
            text: Message text
            parse_mode: HTML, Markdown, or None
            reply_markup: Inline keyboard or reply markup
            
        Returns:
            TelegramResponse
        """
        url = f"{self.base_url}/sendMessage"
        
        payload = {
            "chat_id": chat_id,
            "text": text[:4096],  # Telegram limit
            "parse_mode": parse_mode
        }
        
        if reply_markup:
            payload["reply_markup"] = reply_markup
        
        try:
            response = await self._client.post(url, json=payload)
            
            if response.status_code == 200:
                result = response.json()
                return TelegramResponse(
                    success=True,
                    message_id=result.get("result", {}).get("message_id")
                )
            else:
                return TelegramResponse(
                    success=False,
                    error=response.text
                )
                
        except Exception as e:
            return TelegramResponse(success=False, error=str(e))
    
    async def send_photo(
        self,
        chat_id: int,
        photo: str,  # URL or file_id
        caption: Optional[str] = None
    ) -> TelegramResponse:
        """Send a photo."""
        url = f"{self.base_url}/sendPhoto"
        
        payload = {
            "chat_id": chat_id,
            "photo": photo
        }
        
        if caption:
            payload["caption"] = caption[:1024]
        
        try:
            response = await self._client.post(url, json=payload)
            
            if response.status_code == 200:
                result = response.json()
                return TelegramResponse(
                    success=True,
                    message_id=result.get("result", {}).get("message_id")
                )
            else:
                return TelegramResponse(success=False, error=response.text)
                
        except Exception as e:
            return TelegramResponse(success=False, error=str(e))
    
    async def send_document(
        self,
        chat_id: int,
        document: str,  # URL or file_id
        caption: Optional[str] = None
    ) -> TelegramResponse:
        """Send a document."""
        url = f"{self.base_url}/sendDocument"
        
        payload = {
            "chat_id": chat_id,
            "document": document
        }
        
        if caption:
            payload["caption"] = caption[:1024]
        
        try:
            response = await self._client.post(url, json=payload)
            
            if response.status_code == 200:
                result = response.json()
                return TelegramResponse(
                    success=True,
                    message_id=result.get("result", {}).get("message_id")
                )
            else:
                return TelegramResponse(success=False, error=response.text)
                
        except Exception as e:
            return TelegramResponse(success=False, error=str(e))
    
    async def send_keyboard(
        self,
        chat_id: int,
        text: str,
        buttons: List[List[Dict]]
    ) -> TelegramResponse:
        """Send message with inline keyboard.
        
        Args:
            chat_id: Target chat ID
            text: Message text
            buttons: 2D array of button dicts with 'text' and 'callback_data'
            
        Returns:
            TelegramResponse
        """
        reply_markup = {
            "inline_keyboard": buttons
        }
        
        return await self.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup
        )
    
    async def answer_callback(
        self,
        callback_query_id: str,
        text: str = "",
        show_alert: bool = False
    ) -> bool:
        """Answer a callback query."""
        url = f"{self.base_url}/answerCallbackQuery"
        
        payload = {
            "callback_query_id": callback_query_id,
            "text": text[:200],
            "show_alert": show_alert
        }
        
        try:
            response = await self._client.post(url, json=payload)
            return response.status_code == 200
        except Exception:
            return False
    
    async def set_webhook(self, webhook_url: str) -> bool:
        """Set the webhook URL."""
        url = f"{self.base_url}/setWebhook"
        
        payload = {
            "url": webhook_url,
            "allowed_updates": ["message", "edited_message", "callback_query"]
        }
        
        try:
            response = await self._client.post(url, json=payload)
            return response.status_code == 200
        except Exception:
            return False
    
    async def delete_webhook(self) -> bool:
        """Delete the webhook."""
        url = f"{self.base_url}/deleteWebhook"
        
        try:
            response = await self._client.post(url)
            return response.status_code == 200
        except Exception:
            return False
    
    async def get_me(self) -> Optional[Dict]:
        """Get bot info."""
        url = f"{self.base_url}/getMe"
        
        try:
            response = await self._client.get(url)
            if response.status_code == 200:
                return response.json().get("result")
        except Exception:
            pass
        
        return None
    
    async def close(self):
        """Close HTTP client."""
        await self._client.aclose()
