"""
Reviewer agent — reads the Builder's diff and returns APPROVED or REJECTED.
Uses AI Tunnel (OpenAI-compatible API) to call Claude models.
"""
import json
from openai import OpenAI

from ..config import config
from ..state import AgentState
from ..tools.mcp_client import mcp_session, list_tools, call_tool
from ..tools.registry import make_servers, AGENT_SERVERS

SYSTEM_PROMPT = """You are a senior code reviewer (Reviewer).

Your job:
1. Read the git diff of the Builder's changes in the target workspace.
2. Check for: correctness, security issues, code style, missing tests, spec compliance.
3. Return a structured verdict.

Rules:
- You have READ-ONLY access. Do not write or modify any files.
- Be specific — list exact file paths and line numbers in your issues.
- Only reject if there are real problems. Do not nitpick style unless it is a serious issue.

Output format (last message, always valid JSON):
{
  "result": "APPROVED" | "REJECTED",
  "issues": [
    {"file": "path/to/file", "line": 42, "description": "what is wrong"}
  ],
  "suggestions": ["optional improvement ..."],
  "summary": "one paragraph overall assessment"
}
"""


async def reviewer_node(state: AgentState) -> dict:
    client = OpenAI(
        api_key=config.aitunnel_api_key,
        base_url=config.aitunnel_base_url,
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Target workspace: {state['target_workspace']}\n"
                f"Spec file: {state['target_claude_md']}\n"
                f"Files changed by Builder: {json.dumps(state['artifacts'])}\n\n"
                "Get the git diff and review all changes against the spec."
            ),
        },
    ]

    servers = make_servers(state["target_workspace"])
    async with mcp_session(servers["filesystem"]) as fs:
        async with mcp_session(servers["git"]) as git:
            sessions = {"filesystem": fs, "git": git}
            all_tools: list[dict] = []
            for name in AGENT_SERVERS["reviewer"]:
                all_tools.extend(await list_tools(sessions[name]))

            while True:
                response = client.chat.completions.create(
                    model=config.reviewer_model,
                    max_tokens=4096,
                    tools=all_tools,
                    messages=messages,
                )

                choice = response.choices[0]
                messages.append(choice.message)

                if choice.finish_reason == "stop":
                    break

                if choice.finish_reason == "tool_calls":
                    tool_results = []
                    for tool_call in choice.message.tool_calls:
                        arguments = json.loads(tool_call.function.arguments)
                        result = None
                        for session in sessions.values():
                            try:
                                result = await call_tool(session, tool_call.function.name, arguments)
                                break
                            except Exception:
                                continue
                        tool_results.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": str(result) if result is not None else "error",
                        })
                    messages.extend(tool_results)

    last_text = choice.message.content or "{}"
    try:
        feedback = json.loads(last_text[last_text.rfind("{"):last_text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        feedback = {"result": "REJECTED", "issues": [], "suggestions": [], "summary": last_text}

    return {
        "messages": messages,
        "review_result": feedback.get("result", "REJECTED"),
        "review_feedback": feedback,
    }
