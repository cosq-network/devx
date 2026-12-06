from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from devx.harness.runtime import CancellationToken

if TYPE_CHECKING:
    from devx.harness.backend import BackendToolResult
    from devx.harness.ssh_backend import SshWorkspaceBackend

# Output caps for remote helper commands. Session lists and event tails can be
# large; approval/cancel acknowledgements are tiny.
_LIST_MAX_BYTES = 1_000_000
_EVENTS_MAX_BYTES = 2_000_000
_SMALL_MAX_BYTES = 8_000
_LOGS_MAX_BYTES = 1_000_000

_RUNS_DIR = "$HOME/.devx/remote_runs"

# Session ids are used as a single filename component under
# ``~/.devx/remote_runs``. Reject separators, leading dots, control characters,
# and shell metacharacters so a malicious or mistyped id cannot escape the
# directory (``../``) or alter the generated command.
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class InvalidRemoteSessionId(ValueError):
    """Raised when a remote session id is not a safe path component."""


def is_valid_session_id(session_id: object) -> bool:
    return isinstance(session_id, str) and _SESSION_ID_RE.fullmatch(session_id) is not None


def validate_session_id(session_id: object) -> str:
    """Return ``session_id`` if safe, otherwise raise ``InvalidRemoteSessionId``."""
    if not is_valid_session_id(session_id):
        raise InvalidRemoteSessionId(f"Invalid remote session id: {session_id!r}")
    return cast("str", session_id)


def _session_path(session_id: str, suffix: str) -> str:
    """Build a ``$HOME``-relative path for a validated session id."""
    return f"{_RUNS_DIR}/{validate_session_id(session_id)}{suffix}"


def _run(backend: SshWorkspaceBackend, command: str, *, timeout: float, max_bytes: int) -> BackendToolResult:
    """Invoke ``run_command`` with the full backend contract.

    ``WorkspaceBackend.run_command`` requires ``cancellation`` and
    ``max_bytes``; callers must not rely on optional defaults.
    """
    return backend.run_command(
        command,
        timeout=timeout,
        cancellation=CancellationToken(),
        max_bytes=max_bytes,
    )


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class RemoteSessionInfo:
    session_id: str
    task: str
    workspace: str
    status: str
    pid: int = 0
    current_step: int = 0
    max_iterations: int = 8
    tokens: dict[str, int] = field(default_factory=lambda: {"prompt": 0, "completion": 0, "total": 0})
    started_at: str = ""
    updated_at: str = ""
    error: str | None = None
    pending_approval: dict[str, Any] | None = None
    is_active: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any], is_active: bool = False) -> RemoteSessionInfo:
        tokens_raw = data.get("tokens")
        tokens = {"prompt": 0, "completion": 0, "total": 0}
        if isinstance(tokens_raw, dict):
            tokens_raw_dict = cast("dict[str, Any]", tokens_raw)
            tokens = {key: _as_int(tokens_raw_dict.get(key, 0)) for key in tokens}

        pending = data.get("pending_approval")
        error = data.get("error")
        return cls(
            session_id=str(data.get("session_id", "")),
            task=str(data.get("task", "")),
            workspace=str(data.get("workspace", ".")),
            status=str(data.get("status", "unknown")),
            pid=_as_int(data.get("pid", 0)),
            current_step=_as_int(data.get("current_step", 0)),
            max_iterations=_as_int(data.get("max_iterations", 8), 8),
            tokens=tokens,
            started_at=str(data.get("started_at", "")),
            updated_at=str(data.get("updated_at", "")),
            error=error if isinstance(error, str) else None,
            pending_approval=cast("dict[str, Any] | None", pending)
            if isinstance(pending, dict)
            else None,
            is_active=is_active,
        )


class RemoteSessionClient:
    """Client for discovering, inspecting, and reconnecting to remote VPS sessions."""

    def __init__(self, backend: SshWorkspaceBackend):
        self.backend = backend

    def list_sessions(self) -> list[RemoteSessionInfo]:
        """Discover all remote sessions in ~/.devx/remote_runs/ on the VPS."""
        # Run a quick remote python script to aggregate meta files and check PID liveness
        collector_script = (
            "import glob, json, os, sys\n"
            "runs_dir = os.path.expanduser('~/.devx/remote_runs')\n"
            "results = []\n"
            "for p in glob.glob(os.path.join(runs_dir, '*.meta.json')):\n"
            "    try:\n"
            "        with open(p, 'r', encoding='utf-8') as f:\n"
            "            d = json.load(f)\n"
            "        if not isinstance(d, dict):\n"
            "            continue\n"
            "        try:\n"
            "            pid = int(d.get('pid', 0) or 0)\n"
            "        except (TypeError, ValueError):\n"
            "            pid = 0\n"
            "        active = False\n"
            "        if pid > 0:\n"
            "            try:\n"
            "                os.kill(pid, 0)\n"
            "                active = True\n"
            "            except OSError:\n"
            "                active = False\n"
            "        results.append((d, active))\n"
            "    except Exception:\n"
            "        pass\n"
            "print(json.dumps(results))\n"
        )
        cmd = f"python3 -c {shlex.quote(collector_script)}"
        res = _run(self.backend, cmd, timeout=15.0, max_bytes=_LIST_MAX_BYTES)
        if not res.ok:
            return []

        try:
            decoded = json.loads(res.output.strip() or "[]")
        except (ValueError, TypeError):
            return []
        if not isinstance(decoded, list):
            return []

        sessions: list[RemoteSessionInfo] = []
        for item in cast("list[object]", decoded):
            if not isinstance(item, (list, tuple)):
                continue
            pair = cast("list[object] | tuple[object, ...]", item)
            if len(pair) != 2:
                continue
            meta_raw = pair[0]
            is_active = pair[1]
            if not isinstance(meta_raw, dict):
                continue
            meta_dict = cast("dict[str, Any]", meta_raw)
            if not is_valid_session_id(meta_dict.get("session_id")):
                # Never trust a remote-supplied id to be a safe path component.
                continue
            # If marked running but PID is dead, mark failed/terminated
            status = str(meta_dict.get("status", "unknown"))
            if status == "running" and is_active is not True:
                status = "terminated"
                meta_dict["status"] = status
            sessions.append(RemoteSessionInfo.from_dict(meta_dict, is_active=is_active is True))

        sessions.sort(key=lambda s: s.updated_at or s.started_at, reverse=True)
        return sessions

    def get_session(self, session_id: str) -> RemoteSessionInfo | None:
        """Resolve a session by full id or an unambiguous prefix.

        Lists and completion hints show shortened ids, so accept a prefix as
        long as exactly one session matches. Ambiguous prefixes return ``None``
        rather than risking an attach/cancel against the wrong session.
        """
        validate_session_id(session_id)
        all_sessions = self.list_sessions()
        for s in all_sessions:
            if s.session_id == session_id:
                return s
        matches = [s for s in all_sessions if s.session_id.startswith(session_id)]
        return matches[0] if len(matches) == 1 else None

    def get_events(self, session_id: str, offset: int = 0) -> list[dict[str, Any]]:
        """Fetch remote event lines starting from line offset."""
        remote_path = _session_path(session_id, ".events.jsonl")
        # tail -n +<line> starts from 1-based line number
        start_line = max(1, _as_int(offset) + 1)
        cmd = f"test -f {remote_path} && tail -n +{start_line} {remote_path} || true"
        res = _run(self.backend, cmd, timeout=15.0, max_bytes=_EVENTS_MAX_BYTES)
        if not res.ok or not res.output.strip():
            return []

        events: list[dict[str, Any]] = []
        for line in res.output.splitlines():
            line_str = line.strip()
            if not line_str:
                continue
            try:
                decoded_event = json.loads(line_str)
            except Exception:
                continue
            if isinstance(decoded_event, dict):
                events.append(cast("dict[str, Any]", decoded_event))
        return events

    def submit_approval(self, session_id: str, approved: bool) -> bool:
        """Submit user approval/denial to unblock remote waiting daemon.

        The payload is written to a temporary file and atomically renamed, so a
        daemon polling the path never observes a partially written JSON file.
        ``approved`` must be a real boolean; strings such as ``"false"`` are
        never treated as approval.
        """
        payload = json.dumps(
            {"approved": approved is True, "timestamp": datetime.now(UTC).isoformat()}
        )
        remote_approval = _session_path(session_id, ".approval.json")
        quoted_payload = shlex.quote(payload)
        cmd = (
            f"umask 077 && mkdir -p {_RUNS_DIR} && "
            f"tmp=$(mktemp {remote_approval}.XXXXXX) || exit 1; "
            f"if printf '%s' {quoted_payload} > \"$tmp\"; then "
            f"chmod 600 \"$tmp\" && mv -f \"$tmp\" {remote_approval}; "
            f"else rm -f \"$tmp\"; exit 1; fi"
        )
        res = _run(self.backend, cmd, timeout=10.0, max_bytes=_SMALL_MAX_BYTES)
        return res.ok

    def cancel_session(self, session_id: str) -> bool:
        """Cancel a running remote session.

        Only live daemon states are signalled. Terminal meta files can outlive
        their process, and the OS may later reuse the recorded PID for an
        unrelated process.
        """
        session = self.get_session(session_id)
        if session is None or session.pid <= 0:
            return False
        if session.status not in {"running", "waiting_approval"}:
            return False
        # Send SIGTERM to the process group first, then the process itself.
        pid = session.pid
        cmd = f"kill -TERM -{pid} 2>/dev/null || kill -TERM {pid} 2>/dev/null || true"
        res = _run(self.backend, cmd, timeout=10.0, max_bytes=_SMALL_MAX_BYTES)
        return res.ok

    def get_logs(self, session_id: str, max_lines: int = 200) -> str:
        """Read recent log lines from remote run."""
        remote_log = _session_path(session_id, ".log")
        lines = max(1, _as_int(max_lines, 200))
        cmd = f"test -f {remote_log} && tail -n {lines} {remote_log} || true"
        res = _run(self.backend, cmd, timeout=15.0, max_bytes=_LOGS_MAX_BYTES)
        return res.output if res.ok else ""
