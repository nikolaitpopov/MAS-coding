from typing import Optional
from typing_extensions import TypedDict, NotRequired


class AgentState(TypedDict):
    # ── Input ────────────────────────────────────────────────────────────────
    target_claude_md: str        # Absolute path to target project's CLAUDE.md
    target_workspace: str        # Absolute path to target project root

    # ── Runtime ──────────────────────────────────────────────────────────────
    messages: list               # Per-node conversation history (OpenAI format)
    retry_count: int             # Number of build-review cycles completed
    artifacts: list[str]         # Files created/modified by Builder

    # ── Review ───────────────────────────────────────────────────────────────
    review_result: str           # "APPROVED" | "REJECTED"
    review_feedback: dict        # {issues: [], suggestions: [], summary: str}

    # ── Human gate ───────────────────────────────────────────────────────────
    human_approved: bool
    telegram_message_id: int     # message_id of the approval message in Telegram

    # ── Deploy ───────────────────────────────────────────────────────────────
    deploy_result: Optional[dict]  # {status, url, logs, deployed_at}


def initial_state(target_claude_md: str, target_workspace: str) -> AgentState:
    return AgentState(
        target_claude_md=target_claude_md,
        target_workspace=target_workspace,
        messages=[],
        retry_count=0,
        artifacts=[],
        review_result="",
        review_feedback={},
        human_approved=False,
        telegram_message_id=0,
        deploy_result=None,
    )
