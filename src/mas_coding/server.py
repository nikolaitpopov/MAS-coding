"""
FastAPI server for MAS-coding + aiogram polling for Telegram callbacks.

Routes:
  POST /run  → submit a new pipeline task

Telegram callbacks (approve/reject) are received via aiogram long-polling,
so no public webhook URL is required — works on localhost.
"""
import uuid
import asyncio

from contextlib import asynccontextmanager
from fastapi import FastAPI
from pydantic import BaseModel
from aiogram import Bot, Dispatcher, F
from aiogram.types import CallbackQuery
from langgraph.types import Command

from .config import config
from .graph import build_graph, get_checkpointer
from .tools.notify import tg


# ── Telegram bot + dispatcher ─────────────────────────────────────────────────

bot = Bot(token=config.bot_token)
dp = Dispatcher()


# ── Persistent thread registry (survives server restarts) ────────────────────

import json as _json
from pathlib import Path

_REGISTRY_FILE = Path("thread_registry.json")


def _registry_load() -> dict:
    if _REGISTRY_FILE.exists():
        try:
            return _json.loads(_REGISTRY_FILE.read_text())
        except Exception:
            pass
    return {}


def _registry_save(thread_id: str, target_claude_md: str, target_workspace: str):
    data = _registry_load()
    data[thread_id] = {"claude_md": target_claude_md, "workspace": target_workspace}
    _REGISTRY_FILE.write_text(_json.dumps(data, indent=2))


def _registry_get(thread_id: str) -> tuple[str, str] | None:
    data = _registry_load()
    entry = data.get(thread_id)
    if entry:
        return entry["claude_md"], entry["workspace"]
    return None


@dp.callback_query(F.data.startswith("mas:"))
async def handle_callback(call: CallbackQuery):
    """Handle approve/reject button presses via polling."""
    parts = call.data.split(":")   # ["mas", "approve"|"reject", "<thread_id>"]
    if len(parts) != 3:
        await call.answer()
        return

    _, action, thread_id = parts
    approved = action == "approve"
    label = "✅ Запущено" if approved else "❌ Отменено"

    # Edit the message — remove buttons, show decision
    await call.message.edit_text(
        call.message.text + f"\n\n*{label}*",
        parse_mode="Markdown",
        reply_markup=None,
    )
    await call.answer(label)

    # Resume the paused LangGraph graph
    asyncio.create_task(_resume_graph(thread_id, approved, call.message.message_id))


# ── FastAPI lifespan — start polling alongside uvicorn ───────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    polling_task = asyncio.create_task(
        dp.start_polling(bot, handle_signals=False)
    )
    yield
    polling_task.cancel()
    try:
        await polling_task
    except asyncio.CancelledError:
        pass
    await bot.session.close()


app = FastAPI(lifespan=lifespan)


# ── /run ─────────────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    target_claude_md: str
    target_workspace: str


@app.post("/run")
async def run_pipeline(req: RunRequest):
    thread_id = str(uuid.uuid4())
    asyncio.create_task(_run_graph(thread_id, req.target_claude_md, req.target_workspace))
    return {"thread_id": thread_id, "status": "started"}


async def _run_graph(thread_id: str, target_claude_md: str, target_workspace: str):
    from .state import initial_state
    _registry_save(thread_id, target_claude_md, target_workspace)
    await tg(
        f"🟢 *MAS-Coding запущен*\n"
        f"Thread: `{thread_id}`\n"
        f"Spec: `{target_claude_md}`"
    )
    async with get_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)
        state = initial_state(target_claude_md, target_workspace)
        try:
            await graph.ainvoke(state, config={"configurable": {"thread_id": thread_id}})
        except Exception as exc:
            await tg(f"💥 *MAS-Coding — необработанная ошибка*\n`{exc}`")
            raise


async def _resume_graph(thread_id: str, approved: bool, message_id: int):
    async with get_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)

        resume_input = Command(resume={"approved": approved, "message_id": message_id})
        if not _registry_get(thread_id):
            await tg(f"Старая кнопка: thread_id {thread_id} не найден в реестре. Нажмите на последнее сообщение с кнопкой.", parse_mode=None)

        await graph.ainvoke(
            resume_input,
            config={"configurable": {"thread_id": thread_id}},
        )
