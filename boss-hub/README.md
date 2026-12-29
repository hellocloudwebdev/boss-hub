# Boss Hub

Central orchestrator for the Boss LLM Autonomous System.

An autonomous, self-improving AI system with persistent memory across sessions, multi-agent orchestration, and safe self-modification through sandboxed testing.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Copy environment config
cp .env.example .env
# Edit .env with your API keys

# Run development server
uvicorn main:app --reload

# Or with Docker Compose
docker-compose -f docker/docker-compose.prod.yml up -d

# Or build the production image
docker build -f docker/Dockerfile.prod -t boss-hub .
```

## Architecture

```
boss-hub/
├── main.py                   # FastAPI application + lifespan
├── config/                   # Settings, model router, hot-reload watcher
├── routers/                  # API endpoints
│   ├── chat.py              # /v1/chat + WebSocket broadcast
│   ├── tasks.py             # /v1/task
│   ├── memory.py            # /v1/memory
│   ├── graph.py             # /v1/graph
│   ├── upgrade.py           # /v1/upgrade + lifecycle broadcast
│   ├── admin.py             # /admin/*
│   ├── self_improvement.py  # /v1/self-improvement
│   └── webui.py             # Dashboard + chat UI
├── adapters/                 # Worker wrappers + runtime executor
│   ├── base.py              # Abstract adapter interface
│   ├── omo.py               # oh-my-openagent
│   ├── omc.py               # oh-my-claudecode
│   ├── omx.py               # oh-my-codex
│   └── runtime.py           # Fallback cascade executor (OmO->OMC->OMX)
├── memory/                   # Memory clients + unified manager
│   ├── temporal.py          # claude-mem (SQLite + ChromaDB)
│   ├── structural.py        # graphify (NetworkX AST graph)
│   ├── declarative.py       # cavekit / SPEC.md invariants
│   └── manager.py           # Unified orchestrator with prefetching
├── guardrails/               # Safety mechanisms
│   ├── invariants.py        # §V invariant checker
│   └── sandbox.py           # Docker sandbox manager
├── llm/                      # LLM clients + unified router
│   ├── anthropic_client.py  # Claude API
│   ├── openai_client.py     # OpenAI/GPT API
│   └── unified_client.py    # Provider-agnostic router
├── version_control/          # Git integration
│   └── git_manager.py       # Auto-commit, rollback, diff
├── self_improvement/         # Self-modification engine
│   └── engine.py            # Analysis, diff, validation, execution
├── communication/            # External messaging
│   ├── whatsapp.py          # WhatsApp Business API gateway
│   └── telegram.py          # Telegram Bot API gateway
├── ecc/                      # ECC agent discovery
│   └── agent_discovery.py   # Scan + catalog agents from markdown
├── events/                   # Real-time event bus
│   └── websocket.py         # Singleton broadcast to all clients
├── monitoring/               # Observability
│   ├── health.py            # Periodic component health checks
│   └── metrics.py           # Prometheus-compatible metrics
├── middleware/               # Production middleware stack
│   ├── tracing.py           # X-Request-ID + timing logs
│   ├── auth.py              # API key authentication
│   └── rate_limit.py        # Token bucket rate limiting
├── utils/                    # Utilities
│   ├── logging_config.py    # JSON structured logging
│   ├── job_queue.py         # Priority background queue
│   └── backup.py            # Memory backup + restore
├── templates/                # Jinja2 HTML templates
│   └── dashboard.html       # Real-time dashboard with WebSocket
├── static/                   # CSS/JS assets
│   └── css/style.css
├── docker/                   # Container configs
│   ├── Dockerfile.prod      # Multi-stage production build
│   └── docker-compose.prod.yml
└── tests/                    # Test suite
    ├── conftest.py          # Pytest fixtures
    ├── test_routers.py      # Router integration tests
    ├── test_ecc_integration.py
    ├── test_monitoring.py   # Metrics + health tests
    ├── test_middleware.py   # Auth + rate limit tests
    ├── test_job_queue.py    # Background queue tests
    └── load/                # Load testing
        ├── k6-load-test.js
        └── artillery-config.yml
```

## API Reference

### Chat
- `POST /v1/chat` - Main chat endpoint with intent classification
- `GET /v1/chat/history/{id}` - Get conversation history

### Tasks
- `POST /v1/task` - Submit async task
- `GET /v1/task/{id}` - Get task status
- `GET /v1/tasks` - List all tasks

### Jobs (Background Queue)
- `POST /v1/jobs` - Submit background job (with priority, timeout, retries)
- `GET /v1/jobs/{id}` - Check job status and result
- `GET /v1/jobs` - List jobs with metrics
- `POST /v1/jobs/{id}/cancel` - Cancel pending job

### Memory
- `GET /v1/memory/search` - Search temporal memory
- `GET /v1/memory/timeline` - Get observation timeline
- `POST /v1/memory/observation` - Add observation

### Graph
- `GET /v1/graph/query` - Query knowledge graph
- `GET /v1/graph/path` - Find shortest path
- `GET /v1/graph/neighbors/{id}` - Get node neighbors

### Upgrade
- `POST /v1/upgrade` - Propose self-upgrade
- `POST /v1/upgrade/{id}/approve` - Approve upgrade
- `POST /v1/upgrade/{id}/reject` - Reject upgrade

### ECC Agents
- `GET /v1/ecc/agents` - List all discovered ECC agents
- `GET /v1/ecc/agents/{id}` - Get specific agent
- `GET /v1/ecc/agents/search` - Search by role or tool

### Admin
- `POST /admin/model` - Swap active model
- `GET /admin/models` - List available models
- `POST /admin/panic` - Enter safe mode
- `POST /admin/recover` - Exit safe mode
- `POST /admin/config/reload` - Hot-reload configuration

### System
- `GET /health` - Comprehensive health check (all components)
- `GET /metrics` - Prometheus-compatible metrics endpoint
- `GET /status` - Full system status
- `WS /ws` - WebSocket for real-time event broadcast

## Configuration

Environment variables in `.env`:

| Variable | Description | Default |
|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Claude API key | None |
| `OPENAI_API_KEY` | OpenAI API key | None |
| `GOOGLE_API_KEY` | Gemini API key | None |
| `MOONSHOT_API_KEY` | Moonshot API key | None |
| `ZHIPU_API_KEY` | Zhipu API key | None |
| `BOSS_API_KEY` | Primary API key for auth | None |
| `BOSS_API_KEYS` | Comma-separated secondary keys | None |
| `CLAUDE_MEM_URL` | claude-mem service URL | http://localhost:37777 |
| `WHATSAPP_TOKEN` | WhatsApp auth token | None |
| `TELEGRAM_TOKEN` | Telegram bot token | None |
| `CLAWHIP_WEBHOOK` | Discord/Slack webhook | None |
| `LOG_LEVEL` | Logging level | INFO |
| `LOG_DIR` | Log directory | logs |
| `CORS_ORIGINS` | Allowed CORS origins | * |

## Production Middleware Stack

Requests flow through middleware in this order:

1. **Request Tracing** - Adds `X-Request-ID` and `X-Response-Time` headers
2. **Rate Limiting** - Token bucket per client (60/min default, 30/min chat, 20/min tasks)
3. **API Key Auth** - Protects `/admin/*` and `/v1/*` endpoints
4. **CORS** - Cross-origin request handling

### API Authentication

Protected endpoints require `X-API-Key` header:

```bash
curl -H "X-API-Key: your_key" http://localhost:8000/v1/chat
```

Generate a new key:
```python
from middleware.auth import generate_api_key
key = generate_api_key()  # bh_xxxxxxxx...
```

### Metrics & Monitoring

Prometheus-compatible metrics at `/metrics`:

```
# HELP http_requests_total Total HTTP requests
http_requests_total{method="GET",endpoint="/health",status="200"} 42

# HELP websocket_connections_active Active WebSocket connections
websocket_connections_active 3

# HELP job_queue_depth Current job queue depth
job_queue_depth 0

# HELP system_uptime_seconds System uptime in seconds
system_uptime_seconds 3600
```

Health checks run every 30 seconds and broadcast alerts via WebSocket when components change status.

## Model Router

Hot-swappable model selection across providers:

| Tier | Models | Use Case |
|------|--------|----------|
| quick | Haiku, GPT-4o-mini | Fast responses |
| deep | Sonnet, GPT-4.1, Kimi K2 | Complex tasks |
| visual | Gemini 2.5 Pro | Vision tasks |
| ultrabrain | Opus 4, GPT-5.4, Kimi K2.5 | Hardest problems |

## Workers & Fallback Cascade

| Worker | Repo | Capabilities | Priority |
|--------|------|--------------|----------|
| OmO | oh-my-openagent | Multi-model, LSP, AST-Grep, Browser | 1st |
| OMC | oh-my-claudecode | Team mode, Autopilot, Ultrawork | 2nd |
| OMX | oh-my-codex | Deep-interview, Ralph loop | 3rd |

The `AdapterRuntime` automatically cascades: OmO -> OMC -> OMX on failure, with parallel execution for compatible tasks.

## Memory Layers

| Layer | System | Type | Persistence |
|-------|--------|------|-------------|
| Temporal | claude-mem | SQLite + ChromaDB | Cross-session |
| Structural | graphify | NetworkX AST graph | On-demand |
| Declarative | cavekit | SPEC.md invariants | File-based |

The `MemoryManager` intelligently prefetches relevant context based on intent classification.

## Guardrails

1. **Invariant Checker** - Validates against §V invariants before any change
2. **Sandbox Manager** - Docker-isolated test environment
3. **Test-then-Deploy** - All upgrades tested before deployment
4. **Safe Mode** - Emergency mode blocking non-status operations
5. **Config Watcher** - Auto-reload settings without restart
6. **Health Monitor** - Periodic checks with WebSocket alerts

## Self-Improvement Pipeline

```
Proposal -> Invariant Check -> Sandbox -> Test -> Approve -> Deploy -> Rollback (if fail)
```

## Real-Time Dashboard

The dashboard at `/` shows:
- Live system status with WebSocket updates
- Event log with categorized entries (Chat, Task, Upgrade, System)
- Memory layer status
- Active sandbox count
- Model information

## Testing

```bash
# Run all tests with coverage
pytest --cov=. --cov-report=term

# Run specific test module
pytest tests/test_monitoring.py -v

# Load testing with k6
k6 run tests/load/k6-load-test.js

# Load testing with Artillery
artillery run tests/load/artillery-config.yml
```

## CI/CD

GitHub Actions workflow (`.github/workflows/ci.yml`):
1. Lint with ruff + format check with black
2. Test on Python 3.11 and 3.12 with pytest + coverage
3. Type check with mypy
4. Build Docker image and run health check

## Backup & Restore

```python
from utils.backup import MemoryBackup

backup = MemoryBackup(
    temporal_path="path/to/claude-mem",
    structural_path="path/to/graph.json",
    declarative_path="SPEC.md",
    backup_dir="backups",
    retention_days=30
)

# Create backup
result = await backup.backup(label="pre-upgrade")
# -> {"archive": "backups/backup_20260506_120000_pre-upgrade.tar.gz", ...}

# List backups
backups = await backup.list_backups()

# Restore
result = await backup.restore("backups/backup_20260506_120000.tar.gz")

# Scheduled backups
from utils.backup import BackupScheduler
scheduler = BackupScheduler(backup, interval_hours=24)
await scheduler.start()
```

## License

MIT

---

## Support

If you find this project helpful, consider supporting my work:

[![Buy Me a Coffee](https://img.shields.io/badge/Buy_Me_a_Coffee-neerajdeve-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/neerajdeve)
