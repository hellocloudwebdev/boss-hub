"""Anthropic Claude API client."""

import httpx
from typing import Optional, Dict, Any, List, AsyncGenerator
import json
import time
from dataclasses import dataclass


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    tokens_input: int = 0
    tokens_output: int = 0
    duration_ms: float = 0
    stop_reason: str = ""


class AnthropicClient:
    """Client for Anthropic Claude API."""
    
    def __init__(self, api_key: str, base_url: str = "https://api.anthropic.com"):
        self.api_key = api_key
        self.base_url = base_url
        self.client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json"
            },
            timeout=httpx.Timeout(60.0)
        )
    
    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = "claude-3-5-sonnet-20241022",
        max_tokens: int = 4096,
        temperature: float = 0.7,
        system: Optional[str] = None
    ) -> LLMResponse:
        """Send chat completion request."""
        start = time.time()
        
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": messages
        }
        if system:
            payload["system"] = system
        
        resp = await self.client.post("/v1/messages", json=payload)
        resp.raise_for_status()
        data = resp.json()
        
        content = "\n".join(
            b.get("text", "") for b in data.get("content", [])
            if b.get("type") == "text"
        )
        
        usage = data.get("usage", {})
        
        return LLMResponse(
            content=content,
            model=model,
            provider="anthropic",
            tokens_input=usage.get("input_tokens", 0),
            tokens_output=usage.get("output_tokens", 0),
            duration_ms=(time.time() - start) * 1000,
            stop_reason=data.get("stop_reason", "")
        )
    
    async def stream(self, messages, model="claude-3-5-sonnet", **kwargs):
        """Stream chat completion."""
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            **{k: v for k, v in kwargs.items() if k != "system"}
        }
        if "system" in kwargs:
            payload["system"] = kwargs["system"]
        
        async with self.client.stream("POST", "/v1/messages", json=payload) as resp:
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]": break
                    try:
                        data = json.loads(data_str)
                        if data.get("type") == "content_block_delta":
                            yield data.get("delta", {}).get("text", "")
                    except json.JSONDecodeError:
                        continue
    
    async def close(self):
        await self.client.aclose()
