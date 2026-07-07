"""Pytest configuration and fixtures for Boss Hub tests."""

import pytest
import asyncio
from pathlib import Path
from typing import Dict, Any
import sys

# Add boss-hub to path
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test case."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    from unittest.mock import MagicMock
    
    settings = MagicMock()
    settings.CLAUDE_MEM_URL = "http://localhost:37777"
    settings.GRAPHIFY_PATH = "graphify-out/graph.json"
    settings.SPEC_PATH = "SPEC.md"
    settings.CODES_PATH = "codes"
    settings.ECC_PATH = "codes/everything-claude-code"
    settings.SKILLS_PATH = "~/.boss-hub/skills"
    settings.TASK_TIMEOUT = 60
    settings.MAX_RETRIES = 3
    
    return settings


@pytest.fixture
def mock_app_state(mock_settings):
    """Mock app state for testing."""
    from unittest.mock import MagicMock, AsyncMock
    
    state = MagicMock()
    state.model_router = MagicMock()
    state.model_router.active_model = "claude-3-5-sonnet"
    state.model_router.active_tier = MagicMock()
    state.model_router.active_tier.value = "deep"
    
    state.temporal_memory = MagicMock()
    state.temporal_memory.health = AsyncMock(return_value={"status": "healthy"})
    state.temporal_memory.search = AsyncMock(return_value=[])
    state.temporal_memory.add_observation = AsyncMock(return_value="obs-123")
    
    state.structural_memory = MagicMock()
    state.structural_memory.is_loaded = MagicMock(return_value=True)
    state.structural_memory.query = AsyncMock(return_value={"nodes": [], "edges": []})
    
    state.declarative_memory = MagicMock()
    state.declarative_memory.is_loaded = MagicMock(return_value=True)
    state.declarative_memory.get_invariants = MagicMock(return_value=[])
    
    state.invariant_checker = MagicMock()
    state.invariant_checker.count = MagicMock(return_value=7)
    state.invariant_checker.check_diff = AsyncMock(return_value=[])
    
    state.sandbox_manager = MagicMock()
    state.sandbox_manager.status = MagicMock(return_value={"active_sandboxes": 0})
    
    state.system_state = MagicMock()
    state.system_state.value = "stable"
    
    return state


@pytest.fixture
def ecc_path():
    """Get ECC path."""
    return Path(__file__).parent.parent.parent / "everything-claude-code"


@pytest.fixture
def sample_diff():
    """Sample diff for testing."""
    return """diff --git a/main.py b/main.py
index abc123..def456 100644
--- a/main.py
+++ b/main.py
@@ -1,5 +1,6 @@
 # Boss Hub
 def hello():
-    print("Hello")
+    print("Hello World")
+    return True
"""
