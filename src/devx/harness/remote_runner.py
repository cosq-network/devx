from __future__ import annotations

import shlex
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from devx.harness.runtime import CancellationToken

if TYPE_CHECKING:
    from devx.harness.ssh_backend import SshWorkspaceBackend

# Path to the daemon script, relative to the remote workspace root. Remote
# commands run with the workspace root as their working directory, so the
# launcher must reference this same relative path (writing to ``~/.devx`` is
# not possible when the workspace is elsewhere and is rejected by the backend's
# containment checks).
_DAEMON_REL_PATH = ".devx/remote_daemon.py"


def deploy_remote_daemon(backend: SshWorkspaceBackend) -> str:
    """Ensure the standalone remote daemon script is deployed on the VPS.

    Returns the workspace-relative path to the uploaded daemon script.
    """
    local_daemon_file = Path(__file__).parent / "remote_daemon.py"
    daemon_code = local_daemon_file.read_bytes()

    backend.write_bytes(_DAEMON_REL_PATH, daemon_code)
    return _DAEMON_REL_PATH


def launch_remote_session(
    backend: SshWorkspaceBackend,
    prompt: str,
    *,
    workspace_path: str | None = None,
    approve_all: bool = False,
    max_iterations: int = 8,
) -> tuple[str, int]:
    """Launch an autonomous detached session on the remote VPS.

    Returns (session_id, remote_pid).
    """
    session_id = str(uuid.uuid4())
    remote_ws = str(workspace_path or getattr(getattr(backend, "config", None), "remote_path", None) or ".")

    # 1. Deploy remote daemon (workspace-relative; commands run from the root)
    daemon_path = deploy_remote_daemon(backend)

    # 2. Build launcher command
    # Use python3 with unbuffered output, detached with setsid / nohup
    quoted_task = shlex.quote(prompt)
    quoted_session = shlex.quote(session_id)
    flags = "--approve-all" if approve_all else ""
    cmd = (
        f"umask 077 && mkdir -p ~/.devx/remote_runs && "
        f"setsid python3 -u {shlex.quote(daemon_path)} "
        f"--session-id {quoted_session} "
        f"--task {quoted_task} "
        f"--workspace {shlex.quote(remote_ws)} "
        f"--max-iterations {int(max_iterations)} "
        f"{flags} > ~/.devx/remote_runs/{quoted_session}.log 2>&1 & echo $!"
    )

    res = backend.run_command(
        cmd,
        timeout=30.0,
        cancellation=CancellationToken(),
        max_bytes=16_000,
    )
    if not res.ok:
        raise RuntimeError(f"Failed to launch remote daemon on VPS: {res.output}")

    # Extract PID from stdout
    output = res.output.strip().splitlines()
    pid_str = output[-1].strip() if output else "0"
    try:
        remote_pid = int(pid_str)
    except ValueError:
        remote_pid = 0

    return session_id, remote_pid
