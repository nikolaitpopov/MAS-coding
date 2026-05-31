"""
Human gate — sends a message to Telegram with Approve/Reject inline buttons,
then calls LangGraph interrupt() to pause the graph.

Callback is received via /internal/callback in server.py, which resumes the graph.
Callback data format: "mas:approve:<thread_id>" | "mas:reject:<thread_id>"
"""
from datetime import datetime, timezone
from langgraph.types import interrupt
from langchain_core.runnables import RunnableConfig
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from ..config import config as mas_config
from ..state import AgentState
from ..tools.notify import get_bot


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S UTC")


async def _ask(thread_id: str, text: str) -> bool:
    """Send a Telegram message with Approve/Reject buttons and wait for the answer.

    On LangGraph resume the node is re-executed from the start, so send_message
    is called again.  We wrap it in try/except so a transient network error or a
    duplicate send does not crash the resume path — interrupt() will return the
    stored decision immediately without pausing a second time.
    """
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Запустить", callback_data=f"mas:approve:{thread_id}"),
        InlineKeyboardButton(text="❌ Отмена",    callback_data=f"mas:reject:{thread_id}"),
    ]])
    try:
        await get_bot().send_message(
            chat_id=mas_config.telegram_chat_id,
            text=text,
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
    except Exception as exc:
        # On resume LangGraph re-runs this node; the message was already sent.
        # A network hiccup here must not abort the graph.
        print(f"[gate] send_message skipped/failed (likely resume): {exc}", flush=True)

    decision = interrupt({"thread_id": thread_id})
    return decision.get("approved", False)


# ── Gate before Builder ───────────────────────────────────────────────────────

async def pre_build_gate_node(state: AgentState, config: RunnableConfig) -> dict:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    print(f"[pre_build_gate] thread_id={thread_id!r}", flush=True)
    print(f"[pre_build_gate] target_workspace={state.get('target_workspace')!r}", flush=True)
    retry = state.get("retry_count", 0)
    attempt = f" (попытка {retry + 1}/{mas_config.max_retries})" if retry > 0 else ""

    approved = await _ask(
        thread_id,
        f"🔨 *Запустить Builder{attempt}?* `{_now()}`\n"
        f"Workspace: `{state.get('target_workspace', '?')}`\n"
        f"Spec: `{state.get('target_claude_md', '?')}`",
    )
    return {"human_approved": approved}


# ── Gate before Reviewer ──────────────────────────────────────────────────────

async def pre_review_gate_node(state: AgentState, config: RunnableConfig) -> dict:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    files = "\n".join(f"  • `{a}`" for a in state.get("artifacts", [])) or "  (нет файлов)"

    approved = await _ask(
        thread_id,
        f"🔍 *Запустить Reviewer?* `{_now()}`\n\n"
        f"Builder написал:\n{files}",
    )
    return {"human_approved": approved}


# ── Gate before Deployer ──────────────────────────────────────────────────────

async def pre_deploy_gate_node(state: AgentState, config: RunnableConfig) -> dict:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    fb = state.get("review_feedback", {})
    artifacts = "\n".join(f"  • `{a}`" for a in state.get("artifacts", [])) or "  (нет файлов)"
    suggestions = "\n".join(f"  • {s}" for s in fb.get("suggestions", [])) or "  (нет)"

    approved = await _ask(
        thread_id,
        f"🚀 *Reviewer одобрил. Запустить Deployer?* `{_now()}`\n\n"
        f"*Итог:* {fb.get('summary', '') or '—'}\n\n"
        f"*Файлы:*\n{artifacts}\n\n"
        f"*Замечания:*\n{suggestions}",
    )
    return {"human_approved": approved}


# keep old name as alias for backward compat
human_gate_node = pre_deploy_gate_node
