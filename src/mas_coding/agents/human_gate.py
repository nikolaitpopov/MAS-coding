"""
Human gate — sends diff summary to Telegram with Approve/Reject inline buttons,
then calls LangGraph interrupt() to pause the graph.

Callback is received via /internal/callback in server.py, which resumes the graph.
Callback data format: "mas:approve:<thread_id>" | "mas:reject:<thread_id>"
"""
from langgraph.types import interrupt
from langchain_core.runnables import RunnableConfig
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from ..config import config
from ..state import AgentState


def _build_message(state: AgentState) -> str:
    fb = state["review_feedback"]
    artifacts = "\n".join(f"  • {a}" for a in state["artifacts"]) or "  (none)"
    suggestions = "\n".join(f"  • {s}" for s in fb.get("suggestions", [])) or "  (none)"
    return (
        "🤖 *MAS-Coding — Review Passed*\n\n"
        f"*Summary:* {fb.get('summary', '')}\n\n"
        f"*Changed files:*\n{artifacts}\n\n"
        f"*Reviewer suggestions:*\n{suggestions}\n\n"
        "Deploy to Timeweb?"
    )


async def human_gate_node(state: AgentState, config: RunnableConfig | None = None) -> dict:
    thread_id = (config or {}).get("configurable", {}).get("thread_id", "unknown")

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Approve", callback_data=f"mas:approve:{thread_id}"),
        InlineKeyboardButton(text="❌ Reject",  callback_data=f"mas:reject:{thread_id}"),
    ]])

    bot = Bot(token=mas_config.bot_token)
    await bot.send_message(
        chat_id=mas_config.telegram_chat_id,
        text=_build_message(state),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )
    await bot.session.close()

    # Pause until server.py resumes with the human's decision
    decision = interrupt({"thread_id": thread_id})
    # decision is the value passed via Command(resume=...) in server.py
    approved = decision.get("approved", False)

    return {
        "human_approved": approved,
        "telegram_message_id": decision.get("message_id", 0),
    }


# avoid shadowing the node's `config` parameter
from ..config import config as mas_config  # noqa: E402
