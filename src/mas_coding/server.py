"""
FastAPI server for MAS-coding.

Routes:
  POST /run                → submit a new pipeline task
  POST /internal/callback  → receive forwarded Telegram callback_query from ai-assistant bot
                             (internal only, not exposed publicly)
"""
import uuid
import asyncio

from fastapi import FastAPI
from pydantic import BaseModel
from aiogram import Bot
from langgraph.types import Command

from .config import config
from .graph import build_graph, get_checkpointer

app = FastAPI()


# ── /run ─────────────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    target_claude_md: str   # absolute path on VPS, e.g. /var/www/myapp/CLAUDE.md
    target_workspace: str   # absolute path on VPS, e.g. /var/www/myapp


@app.post("/run")
async def run_pipeline(req: RunRequest):
    thread_id = str(uuid.uuid4())
    asyncio.create_task(_run_graph(thread_id, req.target_claude_md, req.target_workspace))
    return {"thread_id": thread_id, "status": "started"}


async def _run_graph(thread_id: str, target_claude_md: str, target_workspace: str):
    from .state import initial_state
    async with get_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)
        state = initial_state(target_claude_md, target_workspace)
        await graph.ainvoke(state, config={"configurable": {"thread_id": thread_id}})


# ── /internal/callback ───────────────────────────────────────────────────────

@app.post("/internal/callback")
async def internal_callback(callback: dict):
    """
    Receives callback_query forwarded from ai-assistant bot.
    callback_data format: "mas:approve:<thread_id>" | "mas:reject:<thread_id>"
    """
    data = callback.get("data", "")
    parts = data.split(":")          # ["mas", "approve"|"reject", "<thread_id>"]
    if len(parts) != 3:
        return {"ok": True}

    _, action, thread_id = parts
    approved = action == "approve"
    message_id = callback.get("message", {}).get("message_id", 0)
    chat_id = callback.get("message", {}).get("chat", {}).get("id")

    # Edit Telegram message to reflect the decision
    label = "✅ Approved" if approved else "❌ Rejected"
    original_text = callback.get("message", {}).get("text", "")
    bot = Bot(token=config.bot_token)
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=original_text + f"\n\n*Decision: {label}*",
            parse_mode="Markdown",
            reply_markup=None,
        )
        await bot.answer_callback_query(callback.get("id", ""), text=label)
    finally:
        await bot.session.close()

    # Resume the paused LangGraph graph
    asyncio.create_task(_resume_graph(thread_id, approved, message_id))
    return {"ok": True}


async def _resume_graph(thread_id: str, approved: bool, message_id: int):
    async with get_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)
        await graph.ainvoke(
            Command(resume={"approved": approved, "message_id": message_id}),
            config={"configurable": {"thread_id": thread_id}},
        )
