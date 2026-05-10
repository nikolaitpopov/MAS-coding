# MAS-Coding: Multi-Agent Development System

## Overview

A multi-agent system (MAS) for automated software development using LangGraph orchestration
and Model Context Protocol (MCP) for tool access. Three specialized agents collaborate
in a supervised pipeline: **Builder → Reviewer → Human (Telegram) → Deployer**.

The entire system — pipeline, MCP servers, and target project workspace — runs on a
**Timeweb Cloud VPS**. Human approval is handled via a **Telegram bot** with inline
Approve / Reject buttons. Tasks are submitted via a **FastAPI HTTP endpoint**.

---

## Architecture

```
                        ┌─────────────────────────────┐
                        │      Timeweb VPS             │
                        │   1 CPU · 2 GB RAM · 30 GB  │
                        │                             │
  POST /run  ──────────▶│  FastAPI server             │
  (claude_md, workspace)│  (server.py)                │
                        │        │                    │
                        │   ┌────▼────────────────┐   │
                        │   │  LangGraph pipeline  │   │
                        │   │                      │   │
                        │   │  [build]             │   │
                        │   │     │                │   │
                        │   │  [review]            │   │
                        │   │     │ PASS           │   │
                        │   │  [human_gate] ───────┼───┼──▶ Telegram bot
                        │   │     │ (interrupt)    │   │         │
                        │   │     │◀───────────────┼───┼─── callback_query
                        │   │     │ APPROVED       │   │   (Approve / Reject)
                        │   │  [deploy]            │   │
                        │   │  docker-compose      │   │
                        │   │  (local, same VPS)   │   │
                        │   └──────────────────────┘   │
                        │                             │
                        │  Target workspace            │
                        │  /var/www/myapp/             │
                        └─────────────────────────────┘
```

### State Machine (LangGraph)

```
START
  │
  ▼  reads target project's CLAUDE.md (local path on VPS)
[build]
  │
  ▼
[review] ──FAIL + retry < 3──▶ [build]
  │
 PASS
  │
  ▼
[human_gate]  ← sends diff to Telegram, calls interrupt()
  │             graph pauses, state saved to SQLite
  │             Telegram callback resumes graph
  ├── APPROVED ──▶ [deploy] ──▶ END
  │                  (docker-compose up -d --build, local)
  └── REJECTED ──▶ END
```

---

## Agent Roles

### Builder
- **Input**: Local path to target project's `CLAUDE.md` on the VPS
- **Tools**: `filesystem` (read/write), `shell` (run commands), `git` (stage/commit)
- **Model**: `claude-sonnet-4-6`
- **Output**: Modified/created source files in the target workspace

### Reviewer
- **Input**: Git diff of Builder's changes
- **Tools**: `filesystem` (read-only), `shell` (linters + tests), `git` (read diff)
- **Model**: `claude-sonnet-4-6`
- **Output**: `APPROVED` | `REJECTED` with structured JSON feedback

### Human Gate (Telegram)
- **Trigger**: After Reviewer approves
- **Flow**:
  1. Bot sends message to configured `TELEGRAM_CHAT_ID` with diff summary + inline keyboard
  2. LangGraph calls `interrupt()` — graph pauses, state persisted in SQLite
  3. User taps **Approve** or **Reject**
  4. Telegram webhook hits FastAPI `/telegram/webhook`
  5. Handler resumes graph with the decision via checkpointer `thread_id`
- **Library**: `aiogram` 3.x

### Deployer
- **Input**: Approved workspace (local path on VPS)
- **No SSH needed** — pipeline and workspace are on the same server
- **Flow**:
  1. `git pull` in target workspace (sync any remote changes)
  2. `docker-compose up -d --build` in target workspace
  3. Health check: poll `HEALTH_URL` until 200 or timeout
  4. Report status
- **Model**: `claude-haiku-4-5-20251001`

---

## Technology Stack

| Layer             | Technology                              |
|-------------------|-----------------------------------------|
| Orchestration     | LangGraph (`StateGraph` + `interrupt()`) |
| Tool Protocol     | MCP (Model Context Protocol)            |
| LLM Provider      | Anthropic Claude API                    |
| Agent SDK         | `anthropic` Python SDK                  |
| State persistence | LangGraph SQLite Checkpointer           |
| Human gate        | `aiogram` 3.x (Telegram bot)           |
| API server        | FastAPI + Uvicorn                       |
| MCP Servers       | `mcp-server-filesystem`                 |
|                   | `mcp-server-git`                        |
|                   | `mcp-server-shell`                      |
| Deployment target | Local docker-compose on same VPS        |

---

## Project Structure

```
MAS-coding/
├── CLAUDE.md
├── pyproject.toml
├── .env.example
├── mcp_servers/
│   └── config.json
├── memory/
│   ├── MEMORY.md
│   └── project_overview.md
└── src/mas_coding/
    ├── __init__.py
    ├── config.py           ← env vars, model names, Telegram tokens
    ├── state.py            ← AgentState TypedDict + initial_state()
    ├── graph.py            ← StateGraph, routing, thread_id management
    ├── server.py           ← FastAPI: POST /run + Telegram webhook
    ├── agents/
    │   ├── builder.py      ← reads target CLAUDE.md, generates code
    │   ├── reviewer.py     ← git diff review, returns JSON verdict
    │   ├── human_gate.py   ← Telegram message + interrupt()
    │   └── deployer.py     ← local docker-compose up, health check
    └── tools/
        ├── mcp_client.py   ← MCP session manager
        └── registry.py     ← per-agent server allowlists
```

---

## Shared State (AgentState)

```python
class AgentState(TypedDict):
    # Input
    target_claude_md: str        # Absolute path on VPS, e.g. /var/www/myapp/CLAUDE.md
    target_workspace: str        # Absolute path on VPS, e.g. /var/www/myapp

    # Runtime
    messages: Annotated[list, add_messages]
    retry_count: int
    artifacts: list[str]

    # Review
    review_result: str           # "APPROVED" | "REJECTED"
    review_feedback: dict        # {issues[], suggestions[], summary}

    # Human gate
    human_approved: bool
    telegram_message_id: int     # stored so bot can edit the message after decision

    # Deploy
    deploy_result: Optional[dict]  # {status, url, logs, deployed_at}
```

---

## Routing Logic

```python
def route_after_review(state: AgentState) -> str:
    if state["review_result"] == "APPROVED":
        return "human_approval"
    if state["retry_count"] >= config.max_retries:
        return END
    return "build"

def route_after_human(state: AgentState) -> str:
    return "deploy" if state["human_approved"] else END
```

---

## MCP Tool Access Matrix

| Tool                  | Builder | Reviewer | Deployer |
|-----------------------|:-------:|:--------:|:--------:|
| filesystem (read)     |    ✓    |    ✓     |    ✓     |
| filesystem (write)    |    ✓    |    ✗     |    ✗     |
| shell (lint / test)   |    ✓    |    ✓     |    ✗     |
| shell (docker-compose)|    ✗    |    ✗     |    ✓     |
| git (read / diff)     |    ✓    |    ✓     |    ✓     |
| git (commit / push)   |    ✓    |    ✗     |    ✓     |

---

## Timeweb VPS Setup (one-time)

```bash
# System
apt update && apt install -y docker.io docker-compose git python3.11 python3-pip nodejs npm

# uvx (for MCP servers)
pip install uv

# MCP servers
npm install -g @modelcontextprotocol/server-filesystem

# Clone MAS pipeline
git clone <this-repo> /opt/mas-coding
cd /opt/mas-coding && pip install -e .

# Clone target project
git clone <target-repo> /var/www/myapp

# Configure
cp .env.example .env && nano .env

# Run
uvicorn mas_coding.server:app --host 0.0.0.0 --port 8000
```

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `ANTHROPIC_API_KEY` | Anthropic API key |
| `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather |
| `TELEGRAM_CHAT_ID` | Your personal chat ID (get from @userinfobot) |
| `TELEGRAM_WEBHOOK_URL` | Public URL of this server for Telegram callbacks |
| `BUILDER_MODEL` | default: `claude-sonnet-4-6` |
| `REVIEWER_MODEL` | default: `claude-sonnet-4-6` |
| `DEPLOYER_MODEL` | default: `claude-haiku-4-5-20251001` |
| `MAX_RETRIES` | default: `3` |
| `HEALTH_URL` | App health endpoint to poll after deploy |

---

## Key Design Decisions

1. **Everything on one VPS** — pipeline, MCP servers, and target workspace co-located; no SSH between components.
2. **Telegram as human gate** — async, mobile-friendly, no web UI to build.
3. **LangGraph `interrupt()`** — graph pauses on approval, state survives server restarts via SQLite checkpointer.
4. **Deployer is local** — `docker-compose up -d --build` in the workspace directory; no remote execution needed.
5. **Least privilege per agent** — Reviewer is read-only; Deployer cannot write files.
6. **Prompt caching** — system prompts use `cache_control` to reduce cost on repeated runs.

---

*Last updated: 2026-05-01*
