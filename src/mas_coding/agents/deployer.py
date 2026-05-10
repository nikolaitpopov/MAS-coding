"""
Deployer — runs docker-compose in the target workspace (same VPS, no SSH).
"""
import time
import subprocess
from datetime import datetime, timezone
from urllib.request import urlopen
from urllib.error import URLError

from ..config import config
from ..state import AgentState


def _run(cmd: list[str], cwd: str, timeout: int = 120) -> tuple[int, str, str]:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return result.returncode, result.stdout, result.stderr


def _health_check(url: str, timeout_s: int, interval_s: int) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if urlopen(url, timeout=interval_s).getcode() == 200:
                return True
        except (URLError, Exception):
            pass
        time.sleep(interval_s)
    return False


def deployer_node(state: AgentState) -> dict:
    workspace = state["target_workspace"]
    logs: list[str] = []

    # 1. Sync latest commits (workspace is the authoritative copy on VPS)
    rc, out, err = _run(["git", "pull"], cwd=workspace)
    logs.append(f"git pull: rc={rc}\n{out}{err}")
    if rc != 0:
        return _fail(logs, "git pull failed")

    # 2. Build and start containers
    rc, out, err = _run(
        ["docker-compose", "up", "-d", "--build"],
        cwd=workspace,
        timeout=300,
    )
    logs.append(f"docker-compose up: rc={rc}\n{out}{err}")
    if rc != 0:
        return _fail(logs, "docker-compose up failed")

    # 3. Health check
    if config.health_url:
        healthy = _health_check(config.health_url, config.health_timeout_s, config.health_interval_s)
        if not healthy:
            return _fail(logs, f"health check timed out after {config.health_timeout_s}s")
        logs.append("health check: OK")
    else:
        logs.append("health check: skipped (HEALTH_URL not set)")

    return {
        "deploy_result": {
            "status": "success",
            "url": config.health_url,
            "logs": "\n".join(logs),
            "deployed_at": datetime.now(timezone.utc).isoformat(),
        }
    }


def _fail(logs: list[str], reason: str) -> dict:
    return {
        "deploy_result": {
            "status": "failed",
            "reason": reason,
            "logs": "\n".join(logs),
            "deployed_at": datetime.now(timezone.utc).isoformat(),
        }
    }
