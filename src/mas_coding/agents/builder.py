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
from ..tools.notify import tg, md_escape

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
    retry = state.get("retry_count", 0)
    attempt = f" (попытка {retry + 1}/{config.max_retries})" if retry > 0 else ""
    await tg(f"🔨 *Builder запущен{attempt}*\nWorkspace: `{state.get('target_workspace', '?')}`")

    try:
        result = await _builder_node(state)
    except Exception as exc:
        await tg(f"❌ *Builder — ошибка*\n`{exc}`")
        raise

    files = "\n".join(f"  • `{a}`" for a in result.get("artifacts", [])) or "  (нет файлов)"
    await tg(f"✅ *Builder завершён*\n{files}\n\n{md_escape(result.get('summary', ''))}")
    return result


async def _builder_node(state: AgentState) -> dict:
    client = OpenAI(
        api_key=config.aitunnel_api_key,
        base_url=config.aitunnel_base_url,
    )

    task_parts = [
        f"Target workspace: {state.get('target_workspace', '')}",
        f"Spec file: {state.get('target_claude_md', '')}",
    ]
    if state.get("retry_count", 0) > 0 and state.get("review_feedback"):
        fb = state.get("review_feedback", {})
        task_parts.append(
            f"\nPrevious review REJECTED your work. Fix these issues:\n"
            f"Issues: {json.dumps(fb.get('issues', []), indent=2)}\n"
            f"Suggestions: {json.dumps(fb.get('suggestions', []), indent=2)}"
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(task_parts)},
    ]

    servers = make_servers(state.get("target_workspace", ""))
    async with mcp_session(servers["filesystem"]) as fs:
        async with mcp_session(servers["git"]) as git:
            sessions = {"filesystem": fs, "git": git}
            all_tools: list[dict] = []
            for name in AGENT_SERVERS["builder"]:
                tools = await list_tools(sessions[name])
                all_tools.extend(tools)
                print(f"[MCP] {name}: {len(tools)} tools loaded", flush=True)
            # Debug: print first tool schema
            if all_tools:
                import json as _json
                print(f"[MCP] first tool sample:\n{_json.dumps(all_tools[0], indent=2)}", flush=True)

            max_iterations = 20
            iteration = 0
            while iteration < max_iterations:
                call_kwargs = dict(
                    model=config.builder_model,
                    max_tokens=8096,
                    messages=messages,
                )
                if all_tools:
                    call_kwargs["tools"] = all_tools
                response = client.chat.completions.create(**call_kwargs)
                iteration += 1
                print(f"[Builder] iteration {iteration}/{max_iterations}, finish_reason={response.choices[0].finish_reason}", flush=True)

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

            # If loop ended without "stop" — force a final text response (no tools)
            if choice.finish_reason != "stop":
                print("[Builder] iteration limit reached — forcing final summary", flush=True)
                messages.append({
                    "role": "user",
                    "content": (
                        "You have reached the iteration limit. "
                        "Commit all staged/untracked files with git right now if not done yet, "
                        "then respond ONLY with the JSON summary:\n"
                        '{"artifacts": ["path/to/file", ...], "summary": "..."}'
                    ),
                })
                final_resp = client.chat.completions.create(
                    model=config.builder_model,
                    max_tokens=2048,
                    messages=messages,
                    # no tools — force plain text
                )
                choice = final_resp.choices[0]
                messages.append(choice.message)

    last_text = (choice.message.content or "{}") if choice.finish_reason == "stop" else "{}"
    try:
        result = json.loads(last_text[last_text.rfind("{"):last_text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        result = {"artifacts": [], "summary": last_text}

    # Fallback: if artifacts still empty, scan git status for created/modified files
    if not result.get("artifacts"):
        try:
            git_result = await call_tool(sessions["git"], "git_status", {"repo_path": state.get("target_workspace", "")})
            import re as _re
            found = _re.findall(r"(?:new file|modified):\s+(.+)", str(git_result))
            if not found:
                # also pick up untracked files
                found = _re.findall(r"\?\?\s+(.+)", str(git_result))
            result["artifacts"] = [f.strip() for f in found]
            print(f"[Builder] fallback artifacts from git status: {result['artifacts']}", flush=True)
        except Exception as e:
            print(f"[Builder] fallback git status failed: {e}", flush=True)

    return {
        "messages": messages,
        "artifacts": result.get("artifacts", []),
        "summary": result.get("summary", ""),
        "retry_count": state.get("retry_count", 0) + 1,
        "review_result": "",
        "review_feedback": {},
    }
