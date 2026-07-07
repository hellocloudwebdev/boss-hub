"""Model Router - Hot-swappable LLM selection and routing."""

from typing import Dict, List, Optional, Literal
from enum import Enum
from pydantic import BaseModel
import yaml
from pathlib import Path


class ModelTier(str, Enum):
    QUICK = "quick"        # Fast, cheap models
    DEEP = "deep"          # Capable reasoning models
    VISUAL = "visual"      # Vision-capable models
    ULTRABRAIN = "ultrabrain"  # Most powerful models


class ModelProvider(str, Enum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GOOGLE = "google"
    MOONSHOT = "moonshot"
    ZHIPU = "zhipu"
    OPENROUTER = "openrouter"


class ModelConfig(BaseModel):
    id: str
    provider: ModelProvider
    tier: ModelTier
    max_tokens: int = 4096
    supports_vision: bool = False
    supports_tools: bool = True
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0


# Default model registry
DEFAULT_MODELS: Dict[str, ModelConfig] = {
    # Quick tier
    "claude-3-5-haiku": ModelConfig(
        id="claude-3-5-haiku-20241022",
        provider=ModelProvider.ANTHROPIC,
        tier=ModelTier.QUICK,
        max_tokens=8192,
        cost_per_1k_input=0.001,
        cost_per_1k_output=0.005
    ),
    "gpt-4o-mini": ModelConfig(
        id="gpt-4o-mini",
        provider=ModelProvider.OPENAI,
        tier=ModelTier.QUICK,
        max_tokens=16384,
        supports_vision=True,
        cost_per_1k_input=0.00015,
        cost_per_1k_output=0.0006
    ),
    
    # Deep tier
    "claude-3-5-sonnet": ModelConfig(
        id="claude-3-5-sonnet-20241022",
        provider=ModelProvider.ANTHROPIC,
        tier=ModelTier.DEEP,
        max_tokens=8192,
        cost_per_1k_input=0.003,
        cost_per_1k_output=0.015
    ),
    "gpt-4.1": ModelConfig(
        id="gpt-4.1",
        provider=ModelProvider.OPENAI,
        tier=ModelTier.DEEP,
        max_tokens=16384,
        supports_vision=True,
        cost_per_1k_input=0.002,
        cost_per_1k_output=0.008
    ),
    "kimi-k2": ModelConfig(
        id="kimi-k2-0711-preview",
        provider=ModelProvider.MOONSHOT,
        tier=ModelTier.DEEP,
        max_tokens=32768,
        cost_per_1k_input=0.002,
        cost_per_1k_output=0.01
    ),
    
    # Visual tier
    "gemini-2.5-pro": ModelConfig(
        id="gemini-2.5-pro-preview-06-05",
        provider=ModelProvider.GOOGLE,
        tier=ModelTier.VISUAL,
        max_tokens=65536,
        supports_vision=True,
        cost_per_1k_input=0.00125,
        cost_per_1k_output=0.005
    ),
    "gpt-4.1-mini": ModelConfig(
        id="gpt-4.1-mini",
        provider=ModelProvider.OPENAI,
        tier=ModelTier.VISUAL,
        max_tokens=16384,
        supports_vision=True,
        cost_per_1k_input=0.0004,
        cost_per_1k_output=0.0016
    ),
    
    # Ultrabrain tier
    "claude-opus-4": ModelConfig(
        id="claude-opus-4-20250514",
        provider=ModelProvider.ANTHROPIC,
        tier=ModelTier.ULTRABRAIN,
        max_tokens=16384,
        cost_per_1k_input=0.015,
        cost_per_1k_output=0.075
    ),
    "gpt-5.4": ModelConfig(
        id="gpt-5.4",
        provider=ModelProvider.OPENAI,
        tier=ModelTier.ULTRABRAIN,
        max_tokens=32768,
        supports_vision=True,
        cost_per_1k_input=0.01,
        cost_per_1k_output=0.03
    ),
    "kimi-k2.5": ModelConfig(
        id="kimi-k2.5",
        provider=ModelProvider.MOONSHOT,
        tier=ModelTier.ULTRABRAIN,
        max_tokens=131072,
        cost_per_1k_input=0.005,
        cost_per_1k_output=0.02
    ),
    "kimi-k2.6": ModelConfig(
        id="kimi-k2.6",
        provider=ModelProvider.OPENROUTER,
        tier=ModelTier.DEEP,
        max_tokens=65536,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0
    ),
    "glm-4.5": ModelConfig(
        id="glm-4.5",
        provider=ModelProvider.ZHIPU,
        tier=ModelTier.ULTRABRAIN,
        max_tokens=65536,
        cost_per_1k_input=0.003,
        cost_per_1k_output=0.01
    ),
}


class ModelRouter:
    """Routes requests to appropriate models based on tier and availability."""
    
    def __init__(self, config_path: Optional[str] = None):
        self.models = DEFAULT_MODELS.copy()
        self._active_model = "claude-3-5-sonnet"  # Default
        self._active_tier = ModelTier.DEEP
        
        if config_path:
            self._load_config(config_path)
    
    def _load_config(self, path: str) -> None:
        """Load model configuration from YAML file."""
        config_file = Path(path)
        if config_file.exists():
            with open(config_file) as f:
                config = yaml.safe_load(f)
                if config and "models" in config:
                    for name, cfg in config["models"].items():
                        self.models[name] = ModelConfig(**cfg)
                if config and "active_model" in config:
                    self._active_model = config["active_model"]
    
    @property
    def active_model(self) -> str:
        return self._active_model
    
    @property
    def active_tier(self) -> ModelTier:
        return self._active_tier
    
    def get_model(self, name: Optional[str] = None) -> ModelConfig:
        """Get model config by name or return active model."""
        model_name = name or self._active_model
        if model_name not in self.models:
            raise ValueError(f"Unknown model: {model_name}")
        return self.models[model_name]
    
    def set_active_model(self, name: str) -> ModelConfig:
        """Hot-swap active model without restart."""
        if name not in self.models:
            raise ValueError(f"Unknown model: {name}")
        self._active_model = name
        self._active_tier = self.models[name].tier
        return self.models[name]
    
    def get_model_for_tier(self, tier: ModelTier) -> ModelConfig:
        """Get best available model for a tier."""
        for name, config in self.models.items():
            if config.tier == tier:
                return config
        # Fallback to active model
        return self.get_model()
    
    def get_models_by_tier(self, tier: ModelTier) -> List[ModelConfig]:
        """Get all models in a tier."""
        return [m for m in self.models.values() if m.tier == tier]
    
    def estimate_cost(self, input_tokens: int, output_tokens: int, model: Optional[str] = None) -> float:
        """Estimate cost for a request."""
        config = self.get_model(model)
        return (input_tokens * config.cost_per_1k_input / 1000 + 
                output_tokens * config.cost_per_1k_output / 1000)
