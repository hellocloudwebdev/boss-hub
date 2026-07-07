"""Unified LLM Client - Routes to appropriate provider."""

from typing import Optional, Dict, Any, List, AsyncGenerator
from dataclasses import dataclass
from .anthropic_client import AnthropicClient, LLMResponse
from .openai_client import OpenAIClient
from config.models import ModelConfig, ModelProvider


class UnifiedLLMClient:
    """Unified client that routes to Anthropic, OpenAI, Google, or OpenRouter."""
    
    def __init__(
        self,
        anthropic_key: Optional[str] = None,
        openai_key: Optional[str] = None,
        google_key: Optional[str] = None,
        openrouter_key: Optional[str] = None
    ):
        self._anthropic: Optional[AnthropicClient] = None
        self._openai: Optional[OpenAIClient] = None
        self._openrouter: Optional[OpenAIClient] = None
        
        if anthropic_key:
            self._anthropic = AnthropicClient(anthropic_key)
        if openai_key:
            self._openai = OpenAIClient(openai_key)
        if openrouter_key:
            self._openrouter = OpenAIClient(
                api_key=openrouter_key,
                base_url="https://openrouter.ai/api/v1"
            )
    
    def is_available(self, provider: ModelProvider) -> bool:
        if provider == ModelProvider.ANTHROPIC:
            return self._anthropic is not None
        if provider == ModelProvider.OPENAI:
            return self._openai is not None
        if provider == ModelProvider.OPENROUTER:
            return self._openrouter is not None
        return False
    
    async def chat(
        self,
        messages: List[Dict[str, str]],
        model_config: ModelConfig,
        system: Optional[str] = None
    ) -> LLMResponse:
        """Route chat to the appropriate provider."""
        provider = model_config.provider
        
        if provider == ModelProvider.ANTHROPIC and self._anthropic:
            return await self._anthropic.chat(
                messages=messages,
                model=model_config.id,
                max_tokens=model_config.max_tokens,
                system=system
            )
        
        if provider == ModelProvider.OPENAI and self._openai:
            return await self._openai.chat(
                messages=messages,
                model=model_config.id,
                max_tokens=model_config.max_tokens
            )
        
        if provider == ModelProvider.OPENROUTER and self._openrouter:
            return await self._openrouter.chat(
                messages=messages,
                model=model_config.id,
                max_tokens=model_config.max_tokens
            )
        
        raise RuntimeError(f"Provider {provider.value} not available")
    
    async def stream(
        self,
        messages: List[Dict[str, str]],
        model_config: ModelConfig,
        system: Optional[str] = None
    ) -> AsyncGenerator[str, None]:
        """Stream chat completion."""
        provider = model_config.provider
        
        if provider == ModelProvider.ANTHROPIC and self._anthropic:
            async for chunk in self._anthropic.stream(messages, model_config.id, system=system):
                yield chunk
        elif provider == ModelProvider.OPENAI and self._openai:
            async for chunk in self._openai.stream(messages, model_config.id):
                yield chunk
        elif provider == ModelProvider.OPENROUTER and self._openrouter:
            async for chunk in self._openrouter.stream(messages, model_config.id):
                yield chunk
        else:
            raise RuntimeError(f"Provider {provider.value} not available")
    
    async def close(self):
        if self._anthropic:
            await self._anthropic.close()
        if self._openai:
            await self._openai.close()
        if self._openrouter:
            await self._openrouter.close()
