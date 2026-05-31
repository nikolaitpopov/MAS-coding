"""
Per-agent MCP server allowlists.
Each entry maps to a server defined in mcp_servers/config.json.
"""
import sys
import os
from mcp import StdioServerParameters

# Known git locations on Windows
_GIT_CANDIDATES = [
    r"C:\Program Files\Git\cmd\git.exe",
    r"C:\Program Files\Git\bin\git.exe",
    r"C:\Program Files (x86)\Git\cmd\git.exe",
]


def _which(name: str) -> str:
    """
    Resolve executable name to full path.
    On Windows: npx -> npx.cmd; uvx -> looks in ~/.local/bin first.
    """
    if sys.platform == "win32":
        if name == "npx":
            return "npx.cmd"
        if name == "uvx":
            candidate = os.path.expanduser(r"~\.local\bin\uvx.exe")
            return candidate if os.path.isfile(candidate) else "uvx"
    return name


def _git_env() -> dict[str, str]:
    """
    Return env vars that help mcp-server-git find the git executable.
    On Windows git may not be in the PATH inherited by child processes.
    """
    env = dict(os.environ)
    # Ensure git bin dir is in PATH
    for candidate in _GIT_CANDIDATES:
        if os.path.isfile(candidate):
            git_bin = os.path.dirname(candidate)
            if git_bin not in env.get("PATH", ""):
                env["PATH"] = git_bin + os.pathsep + env.get("PATH", "")
            env["GIT_PYTHON_GIT_EXECUTABLE"] = candidate
            break
    return env


def make_servers(workspace: str) -> dict[str, StdioServerParameters]:
    """Return server params scoped to the target workspace."""
    return {
        "filesystem": StdioServerParameters(
            command=_which("npx"),
            args=["-y", "@modelcontextprotocol/server-filesystem", workspace],
        ),
        "git": StdioServerParameters(
            command=_which("uvx"),
            args=["mcp-server-git", "--repository", workspace],
            env=_git_env(),
        ),
    }


# Least-privilege: each agent only gets the servers it needs
AGENT_SERVERS: dict[str, list[str]] = {
    "builder":  ["filesystem", "git"],
    "reviewer": ["filesystem", "git"],
    "deployer": ["filesystem", "git"],
}
