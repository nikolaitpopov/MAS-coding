"""
Thin wrapper around the MCP Python SDK — returns tools in OpenAI function-calling format
so they can be passed directly to the AI Tunnel / OpenAI-compatible API.
"""
import asyncio
from contextlib import asynccontextmanager
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def mcp_session(server_params: StdioServerParameters):
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout=30)
            yield session


def _sanitize_schema(schema: dict) -> dict:
    """
    Strip fields that Claude / AI Tunnel rejects:
    $schema, $id, additionalProperties, default at root level.
    Recursively clean nested 'properties'.
    """
    if not isinstance(schema, dict):
        return schema
    drop = {"$schema", "$id", "default", "examples", "title"}
    cleaned = {k: v for k, v in schema.items() if k not in drop}
    if "properties" in cleaned:
        cleaned["properties"] = {
            k: _sanitize_schema(v)
            for k, v in cleaned["properties"].items()
        }
    # Claude requires 'type' at the root; default to 'object'
    if "type" not in cleaned:
        cleaned["type"] = "object"
    if cleaned.get("type") == "object" and "properties" not in cleaned:
        cleaned["properties"] = {}
    return cleaned


async def list_tools(session: ClientSession) -> list[dict]:
    """Return tools in OpenAI function-calling format with sanitized schemas."""
    response = await session.list_tools()
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": _sanitize_schema(dict(t.inputSchema)),
            },
        }
        for t in response.tools
    ]


async def call_tool(session: ClientSession, name: str, arguments: dict) -> Any:
    result = await session.call_tool(name, arguments=arguments)
    if result.content:
        return result.content[0].text if hasattr(result.content[0], "text") else result.content[0]
    return None