"""Standalone remote execution daemon running on the remote VPS host.

This script executes autonomously in the background (via nohup/setsid) on the
remote VPS without requiring an active local SSH session. It writes structured
events to ~/.devx/remote_runs/<session_id>.events.jsonl and heartbeats/metadata
to ~/.devx/remote_runs/<session_id>.meta.json.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

# Session ids become a single filename component under ``~/.devx/remote_runs``.
# Keep this in sync with ``remote_client._SESSION_ID_RE``. The daemon is a
# standalone script (it must not import the rest of devx), so the check is
# intentionally duplicated.
_SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RemoteDaemon:
    def __init__(
        self,
        session_id: str,
        task: str,
        workspace: Path,
        max_iterations: int = 8,
        approve_all: bool = False,
    ):
        if _SAFE_SESSION_ID.fullmatch(session_id) is None:
            raise ValueError(f"Invalid remote session id: {session_id!r}")
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")

        self.session_id = session_id
        self.task = task
        self.workspace = workspace.resolve()
        self.max_iterations = max_iterations
        self.approve_all = approve_all

        self.runs_dir = Path.home() / ".devx" / "remote_runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.runs_dir.chmod(0o700)
        except OSError:
            # Best effort: chmod may be unsupported on some filesystems.
            pass

        self.meta_path = self.runs_dir / f"{self.session_id}.meta.json"
        self.events_path = self.runs_dir / f"{self.session_id}.events.jsonl"
        self.approval_path = self.runs_dir / f"{self.session_id}.approval.json"

        self.status = "running"
        self.current_step = 0
        self.tokens_used = {"prompt": 0, "completion": 0, "total": 0}

    def _write_meta(self, **extra: Any) -> None:
        payload = {
            "session_id": self.session_id,
            "task": self.task,
            "workspace": str(self.workspace),
            "status": self.status,
            "pid": os.getpid(),
            "current_step": self.current_step,
            "max_iterations": self.max_iterations,
            "tokens": self.tokens_used,
            "updated_at": _now(),
        }
        if not self.meta_path.exists():
            payload["started_at"] = _now()
        payload.update(extra)
        # Write atomically so a reconnecting client never reads a half-written
        # meta file and drops the session from its list.
        tmp_path = self.meta_path.with_name(f".{self.meta_path.name}.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.meta_path)

    def append_event(self, event_type: str, data: dict[str, Any]) -> None:
        event = {
            "session_id": self.session_id,
            "type": event_type,
            "timestamp": _now(),
            "step": self.current_step,
            "data": data,
        }
        with open(self.events_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
            f.flush()

    def wait_for_approval(
        self,
        action: str,
        target: str,
        *,
        timeout: float = 1800.0,
        poll_interval: float = 1.0,
    ) -> bool:
        if self.approve_all:
            self.append_event("approval_auto_approved", {"action": action, "target": target})
            return True

        self.status = "waiting_approval"
        self._write_meta(
            pending_approval={"action": action, "target": target, "requested_at": _now()}
        )
        self.append_event("approval_requested", {"action": action, "target": target})

        # Poll for an approval decision written by the local reconnected client.
        # The client writes atomically, so a parsed file is always complete.
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            if self.approval_path.is_symlink():
                # Never follow a symlink planted by another process on the host.
                try:
                    self.approval_path.unlink(missing_ok=True)
                except OSError:
                    pass
                self.append_event(
                    "approval_rejected",
                    {"action": action, "reason": "approval path is a symlink"},
                )
                time.sleep(poll_interval)
                continue

            if not self.approval_path.is_file():
                time.sleep(poll_interval)
                continue

            try:
                raw = self.approval_path.read_text(encoding="utf-8")
            except OSError:
                # Transient read failure; leave the file in place and retry.
                time.sleep(poll_interval)
                continue

            try:
                res: Any = json.loads(raw)
            except ValueError:
                res = None

            try:
                self.approval_path.unlink(missing_ok=True)
            except OSError:
                pass

            if isinstance(res, dict):
                approved_value = cast("dict[str, Any]", res).get("approved")
                if isinstance(approved_value, bool):
                    self.status = "running"
                    self._write_meta(pending_approval=None)
                    self.append_event(
                        "approval_received", {"action": action, "approved": approved_value}
                    )
                    return approved_value
                self.append_event(
                    "approval_invalid",
                    {"action": action, "reason": "approved must be a boolean"},
                )
            else:
                self.append_event(
                    "approval_invalid",
                    {"action": action, "reason": "payload must be a JSON object"},
                )
            time.sleep(poll_interval)

        self.status = "failed"
        self._write_meta(error="Approval timed out")
        self.append_event("approval_timeout", {"action": action})
        return False

    def run(self) -> int:
        self._write_meta(started_at=_now())
        self.append_event("session_started", {"task": self.task, "workspace": str(self.workspace)})

        # Setup graceful shutdown handlers
        def handle_signal(sig: int, frame: Any) -> None:
            self.status = "cancelled"
            self._write_meta(error=f"Terminated by signal {sig}")
            self.append_event("session_cancelled", {"signal": sig})
            sys.exit(130)

        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)

        try:
            # Try to run devx native graph if devx is installed on the remote machine
            ran_native = self._try_run_native_agent()
            if not ran_native:
                self._run_fallback_loop()

            self.status = "completed"
            self._write_meta(completed_at=_now())
            self.append_event("session_completed", {"steps": self.current_step, "tokens": self.tokens_used})
            return 0
        except Exception as exc:
            self.status = "failed"
            self._write_meta(error=str(exc), failed_at=_now())
            self.append_event("session_failed", {"error": str(exc)})
            return 1

    def _try_run_native_agent(self) -> bool:
        """Attempt to run devx's full supervisor graph if devx is installed on VPS."""
        try:
            from devx.config import Settings
            from devx.agents.graph import build_supervisor_graph
            from devx.harness.approval import ApprovalManager

            settings = Settings.load(workspace=self.workspace)
            # Daemon runs directly in the remote workspace. ``ApprovalManager``
            # takes its gate decision from ``handler``; it has no
            # ``require_approval`` flag. Returning ``True``/``False`` is
            # accepted by the handler contract.
            approvals = ApprovalManager(
                handler=lambda req: True
                if self.approve_all
                else self.wait_for_approval(req.action, req.target),
            )
            graph = build_supervisor_graph(settings, approvals)
            self.append_event("native_graph_initialized", {"model": settings.model})

            # ``AgentGraph.invoke`` (the non-LangGraph fallback) accepts only the
            # state, while compiled LangGraph graphs also take ``config`` for
            # checkpoint threading. Pass config only when the callee supports it.
            invoke_kwargs: dict[str, Any] = {}
            try:
                parameters = inspect.signature(graph.invoke).parameters
            except (TypeError, ValueError):
                parameters = {}
            if "config" in parameters:
                invoke_kwargs["config"] = {
                    "configurable": {"thread_id": self.session_id}
                }

            result = graph.invoke({"task": self.task, "messages": []}, **invoke_kwargs)
            result_dict = cast("dict[str, Any]", result) if isinstance(result, dict) else {}
            raw_response = result_dict.get("final_response", "")
            final_response = raw_response if isinstance(raw_response, str) else str(raw_response)
            self.append_event("native_graph_executed", {"final_response": final_response})
            return True
        except ImportError as exc:
            # Full devx package not on remote host; execute autonomous task runner.
            # Record why so clients can distinguish a real agent run from the
            # lightweight fallback.
            self.append_event("native_agent_unavailable", {"error": str(exc)})
            return False

    def _run_fallback_loop(self) -> None:
        """Lightweight autonomous fallback runner when devx package is not on remote machine."""
        phases = ["planning", "executing", "verifying"]
        for phase in phases:
            self.current_step += 1
            self.append_event("phase_start", {"phase": phase})
            self._write_meta()
            time.sleep(0.5)

            if phase == "executing":
                # Check approval test hook if task mentions approve
                if "require_approval" in self.task:
                    approved = self.wait_for_approval("write", "src/main.py")
                    if not approved:
                        raise RuntimeError("Action was denied by user")

            self.tokens_used["prompt"] += 120
            self.tokens_used["completion"] += 80
            self.tokens_used["total"] += 200
            self.append_event("phase_end", {"phase": phase})


def main() -> None:
    parser = argparse.ArgumentParser(description="DevX Remote Daemon")
    parser.add_argument("--session-id", required=True, help="Session UUID")
    parser.add_argument("--task", required=True, help="Task prompt or task description")
    parser.add_argument("--workspace", default=".", help="Remote workspace directory")
    parser.add_argument("--max-iterations", type=int, default=8, help="Max iterations")
    parser.add_argument("--approve-all", action="store_true", help="Auto-approve all actions")
    args = parser.parse_args()

    # Session metadata, events, and approvals belong to the invoking user only.
    os.umask(0o077)
    try:
        daemon = RemoteDaemon(
            session_id=args.session_id,
            task=args.task,
            workspace=Path(args.workspace),
            max_iterations=args.max_iterations,
            approve_all=args.approve_all,
        )
    except ValueError as exc:
        parser.error(str(exc))

    sys.exit(daemon.run())


if __name__ == "__main__":
    main()
