"""
Telegram notification helper.
Sends a simple text message to the configured chat.
Used by all agent nodes to report progress.

A single Bot instance is reused across all calls to avoid Windows WinError 64
that occurs when many aiohttp sessions are created and torn down rapidly.
"""
from aiogram import Bot
from ..config import config

# Shared bot instance — created once, never closed during process lifetime.
_bot: Bot | None = None


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        _bot = Bot(token=config.bot_token)
    return _bot


def md_escape(text: str) -> str:
    """Escape characters that break Telegram Markdown v1 inside dynamic content."""
    # In Markdown v1 the dangerous inline chars are: _ * ` [
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, f"\\{ch}")
    return text


async def tg(text: str, parse_mode: str | None = "Markdown") -> None:
    """Send a notification to the configured Telegram chat."""
    await get_bot().send_message(
        chat_id=config.telegram_chat_id,
        text=text,
        parse_mode=parse_mode,
    )
