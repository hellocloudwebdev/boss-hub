"""Router Tests - Test API endpoints."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
import sys
from pathlib import Path

# Add boss-hub to path
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestChatRouter:
    """Test chat router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_chat_endpoint(self, client):
        """Test POST /v1/chat endpoint."""
        response = client.post(
            "/v1/chat",
            json={"message": "Hello, Boss!"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "response" in data
        assert "intent" in data
        assert "model_used" in data
        assert "conversation_id" in data
        
        print(f"Chat response: {data}")
    
    def test_chat_with_history(self, client):
        """Test chat with conversation history."""
        response = client.post(
            "/v1/chat",
            json={
                "message": "What did we discuss?",
                "conversation_id": "test-conv-123",
                "history": [
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi there!"}
                ]
            }
        )
        
        assert response.status_code == 200
        print(f"Chat with history: {response.json()}")


class TestTasksRouter:
    """Test tasks router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_create_task(self, client):
        """Test POST /v1/task endpoint."""
        response = client.post(
            "/v1/task",
            json={
                "prompt": "Write a hello world program",
                "adapter": "omo"
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "task_id" in data
        assert data["status"] == "pending"
        
        print(f"Task created: {data}")
    
    def test_list_tasks(self, client):
        """Test GET /v1/tasks endpoint."""
        response = client.get("/v1/tasks")
        
        assert response.status_code == 200
        data = response.json()
        
        assert "tasks" in data
        assert "total" in data
        
        print(f"Tasks list: {data}")


class TestMemoryRouter:
    """Test memory router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_memory_search(self, client):
        """Test GET /v1/memory/search endpoint."""
        response = client.get(
            "/v1/memory/search",
            params={"q": "test query"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        print(f"Memory search: {data}")
    
    def test_memory_timeline(self, client):
        """Test GET /v1/memory/timeline endpoint."""
        response = client.get(
            "/v1/memory/timeline",
            params={"limit": 10}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        print(f"Memory timeline: {data}")


class TestGraphRouter:
    """Test graph router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_graph_query(self, client):
        """Test GET /v1/graph/query endpoint."""
        response = client.get(
            "/v1/graph/query",
            params={"q": "auth flow"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "nodes" in data
        assert "edges" in data
        
        print(f"Graph query: {data}")


class TestAdminRouter:
    """Test admin router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_health_check(self, client):
        """Test GET /health endpoint."""
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["status"] == "healthy"
        assert "state" in data
        
        print(f"Health check: {data}")
    
    def test_system_status(self, client):
        """Test GET /status endpoint."""
        response = client.get("/status")
        
        assert response.status_code == 200
        data = response.json()
        
        assert "state" in data
        assert "active_model" in data
        assert "memory" in data
        
        print(f"System status: {data}")
    
    def test_list_models(self, client):
        """Test GET /admin/models endpoint."""
        response = client.get("/admin/models")
        
        assert response.status_code == 200
        data = response.json()
        
        assert "models" in data
        assert "active_model" in data
        
        print(f"Models: {len(data['models'])} available")
    
    def test_get_config(self, client):
        """Test GET /admin/config endpoint."""
        response = client.get("/admin/config")
        
        assert response.status_code == 200
        data = response.json()
        
        assert "settings" in data
        assert "state" in data
        
        print(f"Config: {data}")


class TestUpgradeRouter:
    """Test upgrade router endpoints."""
    
    @pytest.fixture
    def client(self, mock_app_state):
        """Create test client."""
        from main import app
        app.state.model_router = mock_app_state.model_router
        app.state.temporal_memory = mock_app_state.temporal_memory
        app.state.structural_memory = mock_app_state.structural_memory
        app.state.declarative_memory = mock_app_state.declarative_memory
        app.state.invariant_checker = mock_app_state.invariant_checker
        app.state.sandbox_manager = mock_app_state.sandbox_manager
        app.state.system_state = mock_app_state.system_state
        
        return TestClient(app)
    
    def test_propose_upgrade(self, client, sample_diff):
        """Test POST /v1/upgrade endpoint."""
        response = client.post(
            "/v1/upgrade",
            json={
                "proposal": {
                    "target_file": "main.py",
                    "diff": sample_diff,
                    "description": "Test upgrade",
                    "reason": "Testing upgrade pipeline"
                }
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "upgrade_id" in data
        assert data["status"] == "proposed"
        
        print(f"Upgrade proposed: {data}")
    
    def test_list_upgrades(self, client):
        """Test GET /v1/upgrades endpoint."""
        response = client.get("/v1/upgrades")
        
        assert response.status_code == 200
        data = response.json()
        
        assert "upgrades" in data
        
        print(f"Upgrades: {data}")


# Run tests
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
