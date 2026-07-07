"""Boss Hub configuration settings."""

from pydantic_settings import BaseSettings
from typing import Optional
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = False
    
    # Model API Keys
    ANTHROPIC_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    GOOGLE_API_KEY: Optional[str] = None
    MOONSHOT_API_KEY: Optional[str] = None
    ZHIPU_API_KEY: Optional[str] = None
    OPENROUTER_API_KEY: Optional[str] = None
    BOSS_API_KEY: Optional[str] = None
    BOSS_API_KEYS: Optional[str] = None
    
    # Memory Services
    CLAUDE_MEM_URL: str = "http://localhost:37777"
    GRAPHIFY_PATH: str = "graphify-out/graph.json"
    SPEC_PATH: str = "SPEC.md"
    
    # Sandbox
    SANDBOX_DOCKER_COMPOSE: str = "docker-compose.sandbox.yml"
    SANDBOX_TIMEOUT: int = 300  # 5 minutes
    
    # Communication
    WHATSAPP_TOKEN: Optional[str] = None
    TELEGRAM_TOKEN: Optional[str] = None
    CLAWHIP_WEBHOOK: Optional[str] = None
    
    # Paths
    CODES_PATH: str = "codes"
    SKILLS_PATH: str = "~/.boss-hub/skills"
    ECC_PATH: str = "codes/everything-claude-code"
    
    # Guardrails
    TASK_TIMEOUT: int = 60  # seconds
    MAX_RETRIES: int = 3
    SAFE_MODE_AUTO: bool = False
    
    # Phase 04: Logging & CORS
    LOG_LEVEL: str = "INFO"
    LOG_DIR: Optional[str] = "logs"
    CORS_ORIGINS: list = ["*"]
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()


settings = get_settings()
