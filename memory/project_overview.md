---
name: MAS-coding project overview
description: Core goals, stack, and confirmed decisions for the multi-agent development system
type: project
---

Building a multi-agent system (MAS) for automated software development.

**Roles:** Builder → Reviewer → Human Gate (Telegram) → Deployer.

**Builder input:** Reads the *target project's own* `CLAUDE.md` file as task spec (local path on Timeweb VPS).

**Deploy target:** Local docker-compose on the same Timeweb VPS — no SSH between components.

**Human-in-the-loop:** Telegram bot with Approve/Reject inline buttons. LangGraph `interrupt()` pauses the graph; Telegram webhook resumes it.

**The MAS pipeline itself runs on Timeweb** (1 CPU · 2 GB RAM · 30 GB NVMe). The target project workspace also lives on the same VPS.

**Stack:** LangGraph (StateGraph + interrupt), MCP (filesystem/git/shell), Anthropic Claude API, SQLite checkpointer, aiogram 3.x, FastAPI + uvicorn.

**Entry points:**
- `POST /run` — submit a new pipeline task
- `POST /telegram/webhook` — Telegram callback to resume a paused graph

**Why:** User wants LLM API calls to originate from Timeweb IP address.

**How to apply:** No SSH in Deployer. No CLI prompts in human gate. Thread IDs embedded in Telegram messages for webhook-to-graph routing.

**Open questions (as of 2026-05-01):**
- Parallel builders for multi-module tasks?
- Persistent memory / vector store for cross-session context?
- Notification on deploy completion (Telegram message)?
