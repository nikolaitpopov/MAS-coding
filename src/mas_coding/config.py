import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # AI Tunnel (OpenAI-compatible proxy for Anthropic models)
    aitunnel_api_key: str = os.environ["AITUNNEL_API_KEY"]
    aitunnel_base_url: str = "https://api.aitunnel.ru/v1"

    # Models — use Claude model names as supported by AI Tunnel
    builder_model: str = os.getenv("BUILDER_MODEL", "claude-sonnet-4.6")
    reviewer_model: str = os.getenv("REVIEWER_MODEL", "claude-sonnet-4.6")
    deployer_model: str = os.getenv("DEPLOYER_MODEL", "claude-haiku-4.5")

    # Pipeline
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))

    # Telegram — shared bot token with ai-assistant
    bot_token: str = os.environ["BOT_TOKEN"]
    telegram_chat_id: int = int(os.environ["TELEGRAM_CHAT_ID"])

    # Health check
    health_url: str = os.getenv("HEALTH_URL", "")
    health_timeout_s: int = 30
    health_interval_s: int = 5


config = Config()
