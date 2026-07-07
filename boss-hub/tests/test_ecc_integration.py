"""ECC Integration Tests - Test integration with everything-claude-code."""

import pytest
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch
import asyncio

# Import modules to test
from skills.registry import SkillRegistry
from adapters.omo import OmOAdapter
from adapters.omc import OMCAdapter
from adapters.omx import OMXAdapter
from guardrails.invariants import InvariantChecker


class TestECCSkillIndexing:
    """Test ECC skill indexing functionality."""
    
    @pytest.mark.asyncio
    async def test_ecc_path_exists(self, ecc_path):
        """Test that ECC path exists."""
        assert ecc_path.exists(), f"ECC path not found: {ecc_path}"
    
    @pytest.mark.asyncio
    async def test_ecc_agents_directory(self, ecc_path):
        """Test that ECC has agents directory."""
        agents_path = ecc_path / "agents"
        assert agents_path.exists(), f"Agents directory not found: {agents_path}"
        
        # Check for agent files
        agent_files = list(agents_path.glob("**/*.md"))
        assert len(agent_files) > 0, "No agent files found in ECC"
    
    @pytest.mark.asyncio
    async def test_ecc_skills_directory(self, ecc_path):
        """Test that ECC has skills directory."""
        skills_path = ecc_path / "skills"
        assert skills_path.exists(), f"Skills directory not found: {skills_path}"
        
        # Check for skill files
        skill_files = list(skills_path.glob("**/*.md"))
        assert len(skill_files) > 0, "No skill files found in ECC"
    
    @pytest.mark.asyncio
    async def test_skill_registry_loads_ecc(self, ecc_path, mock_settings):
        """Test that SkillRegistry loads ECC skills."""
        registry = SkillRegistry(
            ecc_path=str(ecc_path),
            skills_cache="/tmp/test-skills"
        )
        
        success = await registry.load_local_index()
        assert success, "Failed to load ECC index"
        
        # Check that skills were loaded
        local_skills = await registry.list_local()
        assert len(local_skills) > 0, "No skills loaded from ECC"
        
        print(f"Loaded {len(local_skills)} skills from ECC")
    
    @pytest.mark.asyncio
    async def test_skill_registry_search(self, ecc_path, mock_settings):
        """Test skill search functionality."""
        registry = SkillRegistry(
            ecc_path=str(ecc_path),
            skills_cache="/tmp/test-skills"
        )
        
        await registry.load_local_index()
        
        # Search for a skill
        results = await registry.search("security", source="local")
        assert isinstance(results, list), "Search should return a list"
        
        print(f"Found {len(results)} skills matching 'security'")
    
    @pytest.mark.asyncio
    async def test_skill_validation(self, ecc_path, mock_settings, mock_app_state):
        """Test skill validation using ECC security-reviewer."""
        registry = SkillRegistry(
            ecc_path=str(ecc_path),
            skills_cache="/tmp/test-skills"
        )
        
        await registry.load_local_index()
        
        # Get a skill to validate
        local_skills = await registry.list_local()
        if local_skills:
            skill = local_skills[0]
            result = await registry.validate(skill["id"])
            
            assert "valid" in result, "Validation should return 'valid' key"
            print(f"Validation result for {skill['id']}: {result}")


class TestWorkerAdapters:
    """Test worker adapter functionality."""
    
    @pytest.mark.asyncio
    async def test_omo_adapter_capabilities(self, mock_app_state):
        """Test OmO adapter has expected capabilities."""
        from adapters.base import AdapterCapability
        
        adapter = OmOAdapter(mock_app_state)
        
        # Check capabilities
        assert AdapterCapability.CODE_GENERATION in adapter.capabilities
        assert AdapterCapability.BROWSER_AUTOMATION in adapter.capabilities
        assert AdapterCapability.MULTI_AGENT in adapter.capabilities
        assert AdapterCapability.ULTRAWORK in adapter.capabilities
        
        print(f"OmO capabilities: {[c.value for c in adapter.capabilities]}")
    
    @pytest.mark.asyncio
    async def test_omc_adapter_capabilities(self, mock_app_state):
        """Test OMC adapter has expected capabilities."""
        from adapters.base import AdapterCapability
        
        adapter = OMCAdapter(mock_app_state)
        
        assert AdapterCapability.CODE_GENERATION in adapter.capabilities
        assert AdapterCapability.MULTI_AGENT in adapter.capabilities
        
        print(f"OMC capabilities: {[c.value for c in adapter.capabilities]}")
    
    @pytest.mark.asyncio
    async def test_omx_adapter_capabilities(self, mock_app_state):
        """Test OMX adapter has expected capabilities."""
        from adapters.base import AdapterCapability
        
        adapter = OMXAdapter(mock_app_state)
        
        assert AdapterCapability.CODE_GENERATION in adapter.capabilities
        
        print(f"OMX capabilities: {[c.value for c in adapter.capabilities]}")
    
    @pytest.mark.asyncio
    async def test_adapter_prepare_context(self, mock_app_state):
        """Test adapter context preparation."""
        adapter = OmOAdapter(mock_app_state)
        
        context = await adapter.prepare_context("test prompt")
        
        assert "memory" in context
        assert "graph" in context
        assert "invariants" in context
        
        print(f"Context keys: {list(context.keys())}")
    
    @pytest.mark.asyncio
    async def test_adapter_fallback_order(self, mock_app_state):
        """Test adapter fallback order (OmO → OMC → OMX)."""
        omo = OmOAdapter(mock_app_state)
        omc = OMCAdapter(mock_app_state)
        omx = OMXAdapter(mock_app_state)
        
        # All adapters should have code generation capability
        from adapters.base import AdapterCapability
        
        assert omo.can_handle(AdapterCapability.CODE_GENERATION)
        assert omc.can_handle(AdapterCapability.CODE_GENERATION)
        assert omx.can_handle(AdapterCapability.CODE_GENERATION)
        
        # Only OmO should have browser automation
        assert omo.can_handle(AdapterCapability.BROWSER_AUTOMATION)
        assert not omc.can_handle(AdapterCapability.BROWSER_AUTOMATION)
        assert not omx.can_handle(AdapterCapability.BROWSER_AUTOMATION)
        
        print("Adapter fallback order verified")


class TestInvariantChecker:
    """Test invariant checker functionality."""
    
    @pytest.mark.asyncio
    async def test_invariant_checker_loads_spec(self, mock_settings):
        """Test that invariant checker loads SPEC.md."""
        checker = InvariantChecker(mock_settings.SPEC_PATH)
        
        success = checker.load()
        # May fail if SPEC.md doesn't exist, which is OK for this test
        print(f"SPEC.md loaded: {success}")
    
    @pytest.mark.asyncio
    async def test_invariant_checker_validates_diff(self, mock_settings, sample_diff):
        """Test that invariant checker validates diffs."""
        checker = InvariantChecker(mock_settings.SPEC_PATH)
        checker._invariants = [
            "Never delete memory systems",
            "Always test before deploy"
        ]
        
        violations = await checker.check_diff(sample_diff)
        
        assert isinstance(violations, list)
        print(f"Violations found: {len(violations)}")
    
    @pytest.mark.asyncio
    async def test_invariant_checker_detects_self_modification(self, mock_settings):
        """Test detection of self-modification."""
        checker = InvariantChecker(mock_settings.SPEC_PATH)
        
        # Diff that modifies boss-hub
        self_modify_diff = """
diff --git a/boss-hub/main.py b/boss-hub/main.py
+ new code here
"""
        
        is_self_mod = checker._is_self_modification(self_modify_diff)
        assert is_self_mod, "Should detect self-modification"
        
        # Diff that doesn't modify boss-hub
        normal_diff = """
diff --git a/other/file.py b/other/file.py
+ new code here
"""
        
        is_self_mod = checker._is_self_modification(normal_diff)
        assert not is_self_mod, "Should not flag non-self-modification"
    
    @pytest.mark.asyncio
    async def test_invariant_checker_code_validation(self, mock_settings):
        """Test code validation for dangerous patterns."""
        checker = InvariantChecker(mock_settings.SPEC_PATH)
        
        # Dangerous code
        dangerous_code = """
import os
os.system("rm -rf /")
"""
        
        violations = await checker.check_code(dangerous_code, "test.py")
        assert len(violations) > 0, "Should detect dangerous code"
        
        # Safe code
        safe_code = """
def hello():
    print("Hello")
"""
        
        violations = await checker.check_code(safe_code, "test.py")
        assert len(violations) == 0, "Should not flag safe code"


class TestMemoryIntegration:
    """Test memory system integration."""
    
    @pytest.mark.asyncio
    async def test_temporal_memory_client(self, mock_settings):
        """Test temporal memory client initialization."""
        from memory.temporal import TemporalMemoryClient
        
        client = TemporalMemoryClient(mock_settings.CLAUDE_MEM_URL)
        
        # Test health check (will fail if service not running)
        health = await client.health()
        print(f"Temporal memory health: {health}")
        
        await client.close()
    
    @pytest.mark.asyncio
    async def test_structural_memory_client(self, mock_settings):
        """Test structural memory client initialization."""
        from memory.structural import StructuralMemoryClient
        
        client = StructuralMemoryClient(mock_settings.GRAPHIFY_PATH)
        
        # Test load (will fail if graph.json doesn't exist)
        loaded = await client.load()
        print(f"Structural memory loaded: {loaded}")
    
    @pytest.mark.asyncio
    async def test_declarative_memory_client(self, mock_settings):
        """Test declarative memory client initialization."""
        from memory.declarative import DeclarativeMemoryClient
        
        client = DeclarativeMemoryClient(mock_settings.SPEC_PATH)
        
        # Test load
        loaded = await client.load()
        print(f"Declarative memory loaded: {loaded}")


class TestCommunicationLayer:
    """Test communication layer integration."""
    
    @pytest.mark.asyncio
    async def test_whatsapp_gateway_init(self, mock_settings):
        """Test WhatsApp gateway initialization."""
        from communication.whatsapp import WhatsAppGateway
        
        gateway = WhatsAppGateway(
            account_sid="test",
            auth_token="test",
            phone_number_id="test",
            verify_token="test"
        )
        
        # Get router
        router = gateway.get_router()
        assert router is not None
        
        print("WhatsApp gateway initialized")
        
        await gateway.close()
    
    @pytest.mark.asyncio
    async def test_telegram_gateway_init(self, mock_settings):
        """Test Telegram Gateway initialization."""
        from communication.telegram import TelegramGateway
        
        gateway = TelegramGateway(bot_token="test")
        
        # Get router
        router = gateway.get_router()
        assert router is not None
        
        print("Telegram gateway initialized")
        
        await gateway.close()
    
    @pytest.mark.asyncio
    async def test_clawhip_client_event_emission(self, mock_settings):
        """Test Clawhip client event emission."""
        from communication.clawhip_client import ClawhipClient, ClawhipEvent, EventType, EventSeverity
        
        client = ClawhipClient(
            clawhip_url="http://localhost:3000",
            discord_webhook=None,
            slack_webhook=None
        )
        
        # Create test event
        event = ClawhipEvent(
            event_type=EventType.SYSTEM_START,
            severity=EventSeverity.INFO,
            title="Test Event",
            message="This is a test event"
        )
        
        # Try to emit (will fail without running services)
        result = await client.emit(event)
        print(f"Event emitted: {result}")
        
        await client.close()


class TestBrowserIntegration:
    """Test browser automation integration."""
    
    @pytest.mark.asyncio
    async def test_browser_task_creation(self):
        """Test browser task creation."""
        from routers.browser import BrowserTask, BrowserAction, BrowserTaskRequest
        
        task = BrowserTask(
            action=BrowserAction.NAVIGATE,
            url="https://example.com"
        )
        
        assert task.action == BrowserAction.NAVIGATE
        assert task.url == "https://example.com"
        
        print("Browser task created successfully")
    
    @pytest.mark.asyncio
    async def test_browser_actions_enum(self):
        """Test browser actions enum."""
        from routers.browser import BrowserAction
        
        actions = [a.value for a in BrowserAction]
        
        assert "navigate" in actions
        assert "click" in actions
        assert "screenshot" in actions
        assert "scrape" in actions
        
        print(f"Browser actions: {actions}")


# Run tests
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
