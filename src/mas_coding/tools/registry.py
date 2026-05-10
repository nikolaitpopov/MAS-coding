"""
Per-agent MCP server allowlists.
Each entry maps to a server defined in mcp_servers/config.json.
"""
from mcp import StdioServerParameters


def make_servers(workspace: str) -> dict[str, StdioServerParameters]:
    """Return server params scoped to the target workspace."""
    return {
        "filesystem": StdioServerParameters(
            command="npx",
            args=["-y", "@modelcontextprotocol/server-filesystem", workspace],
        ),
        "git": StdioServerParameters(
            command="mcp-server-git",
            args=["--repository", workspace],
        ),
    }


# Least-privilege: each agent only gets the servers it needs
AGENT_SERVERS: dict[str, list[str]] = {
    "builder":  ["filesystem", "git"],
    "reviewer": ["filesystem", "git"],
    "deployer": ["filesystem", "git"],
}
