"""
LangGraph StateGraph — Builder → Reviewer → Human Gate (Telegram) → Deployer.
"""
import asyncio
import uuid
from contextlib import asynccontextmanager

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from .state import AgentState, initial_state
from .agents.builder import builder_node
from .agents.reviewer import reviewer_node
from .agents.human_gate import human_gate_node
from .agents.deployer import deployer_node
from .config import config


# ── Routing ──────────────────────────────────────────────────────────────────

def route_after_review(state: AgentState) -> str:
    result = state["review_result"]
    retry = state["retry_count"]
    print(f"[ROUTE] review_result={result!r}, retry_count={retry}", flush=True)
    if result == "APPROVED":
        print("[ROUTE] → human_approval", flush=True)
        return "human_approval"
    if retry >= config.max_retries:
        print(f"[ROUTE] → END (max retries {retry} reached)", flush=True)
        return END
    print(f"[ROUTE] → build (retry {retry})", flush=True)
    return "build"


def route_after_human(state: AgentState) -> str:
    approved = state["human_approved"]
    print(f"[ROUTE] human_approved={approved}", flush=True)
    return "deploy" if approved else END


# ── Checkpointer ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def get_checkpointer():
    async with AsyncSqliteSaver.from_conn_string("mas_coding.db") as cp:
        yield cp


# ── Graph definition ─────────────────────────────────────────────────────────

def build_graph(checkpointer=None):
    g = StateGraph(AgentState)

    g.add_node("build", builder_node)
    g.add_node("review", reviewer_node)
    g.add_node("human_approval", human_gate_node)
    g.add_node("deploy", deployer_node)

    g.set_entry_point("build")
    g.add_edge("build", "review")

    g.add_conditional_edges(
        "review",
        route_after_review,
        {"human_approval": "human_approval", "build": "build", END: END},
    )
    g.add_conditional_edges(
        "human_approval",
        route_after_human,
        {"deploy": "deploy", END: END},
    )
    g.add_edge("deploy", END)

    return g.compile(checkpointer=checkpointer)


# ── CLI entry point ───────────────────────────────────────────────────────────

async def run(target_claude_md: str, target_workspace: str) -> dict:
    thread_id = str(uuid.uuid4())
    async with get_checkpointer() as checkpointer:
        graph = build_graph(checkpointer)
        state = initial_state(target_claude_md, target_workspace)
        result = await graph.ainvoke(
            state,
            config={"configurable": {"thread_id": thread_id}},
        )
    return result


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("Usage: python -m mas_coding.graph <path/to/CLAUDE.md> <path/to/workspace>")
        sys.exit(1)
    asyncio.run(run(sys.argv[1], sys.argv[2]))
