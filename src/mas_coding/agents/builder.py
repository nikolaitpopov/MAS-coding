"""
Builder agent — reads the target project's CLAUDE.md and generates/modifies code.
Uses AI Tunnel (OpenAI-compatible API) to call Claude models.
"""
import json
from openai import OpenAI

from ..config import config
from ..state import AgentState
from ..tools.mcp_client import mcp_session, list_tools, call_tool
from ..tools.registry import make_servers, AGENT_SERVERS

SYSTEM_PROMPT = """You are a senior software engineer (Builder).

Your job:
1. Read the CLAUDE.md spec file at the path provided in the task.
2. Understand what needs to be built or changed.
3. Write or modify source files in the target workspace to fulfil the spec.
4. Use the available tools: read/write files, commit with git.

Rules:
- Only modify files inside the target workspace.
- Return a concise summary of every file you created or modified.
- If you received review feedback from a previous attempt, address every issue listed.

Output format (last message): JSON object:
{
  "artifacts": ["relative/path/to/file", ...],
  "summary": "what was built and why"
}
"""


async def builder_node(state: AgentState) -> dict:
    client = OpenAI(
        api_key=config.aitunnel_api_key,
        base_url=config.aitunnel_base_url,
    )

    task_parts = [
        f"Target workspace: {state['target_workspace']}",
        f"Spec file: {state['target_claude_md']}",
    ]
    if state["retry_count"] > 0 and state["review_feedback"]:
        fb = state["review_feedback"]
        task_parts.append(
            f"\nPrevious review REJECTED your work. Fix these issues:\n"
            f"Issues: {json.dumps(fb.get('issues', []), indent=2)}\n"
            f"Suggestions: {json.dumps(fb.get('suggestions', []), indent=2)}"
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(task_parts)},
    ]

    servers = make_servers(state["target_workspace"])
    async with mcp_session(servers["filesystem"]) as fs:
        async with mcp_session(servers["git"]) as git:
            sessions = {"filesystem": fs, "git": git}
            all_tools: list[dict] = []
            for name in AGENT_SERVERS["builder"]:
                all_tools.extend(await list_tools(sessions[name]))

            while True:
                response = client.chat.completions.create(
                    model=config.builder_model,
                    max_tokens=8096,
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
        result = json.loads(last_text[last_text.rfind("{"):last_text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        result = {"artifacts": [], "summary": last_text}

    return {
        "messages": messages,
        "artifacts": result.get("artifacts", []),
        "retry_count": state["retry_count"] + 1,
        "review_result": "",
        "review_feedback": {},
    }
