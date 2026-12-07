"""Tests for secret scanning/redaction in WorkspaceTools command output."""
from __future__ import annotations

from pathlib import Path

from devx.harness.backend import BackendToolResult, WorkspaceBackend
from devx.harness.permissions import PermissionPolicy
from devx.harness.runtime import CancellationToken
from devx.harness.tools import WorkspaceTools


class FakeBackend(WorkspaceBackend):
    def __init__(self, root: Path, output: str = "", ok: bool = True, exit_code: int = 0):
        self._root = str(root)
        self._output = output
        self._ok = ok
        self._exit_code = exit_code

    @property
    def root(self) -> str:
        return self._root

    @property
    def is_remote(self) -> bool:
        return False

    def read_bytes(self, rel_path: str, max_bytes=None):
        return b""

    def write_bytes(self, rel_path: str, data: bytes):
        pass

    def exists(self, rel_path: str):
        return False

    def is_file(self, rel_path: str):
        return False

    def is_dir(self, rel_path: str):
        return True

    def stat_size(self, rel_path: str):
        return 0

    def remove(self, rel_path: str):
        return False

    def list_dir(self, rel_path: str = "."):
        return []

    def walk_files(self, max_files=200, code_exts=None):
        return []

    def file_hash(self, rel_path: str):
        return None

    def run_command(self, command, timeout, cancellation, max_bytes):
        return BackendToolResult(self._ok, self._output, self._exit_code)

    def close(self):
        return None


def _make_tools(tmp_path: Path, secret_scan_mode: str, output: str):
    policy = PermissionPolicy(tmp_path, approval_required=False)
    backend = FakeBackend(tmp_path, output=output, ok=True, exit_code=0)
    return WorkspaceTools(policy, backend=backend, secret_scan_mode=secret_scan_mode)


def test_run_command_output_redacted_in_redact_mode(tmp_path: Path):
    # Use a pattern the scanner recognizes (GitHub token style)
    secret = "ghp_" + "A" * 36
    tools = _make_tools(tmp_path, "redact", f"token={secret}\n")
    res = tools.run(["echo", "hi"], approved=True)
    assert res.ok
    assert "ghp_" not in res.output
    assert "[REDACTED]" in res.output
    assert res.warning is not None
    assert "command output" in res.warning.lower()


def test_run_command_output_warned_in_warn_mode(tmp_path: Path):
    secret = "ghp_" + "A" * 36
    tools = _make_tools(tmp_path, "warn", f"token={secret}\n")
    res = tools.run(["echo", "hi"], approved=True)
    assert res.ok
    assert secret in res.output  # not redacted
    assert res.warning is not None
    assert "command output" in res.warning.lower()


def test_run_command_output_blocked_in_block_mode(tmp_path: Path):
    secret = "ghp_" + "A" * 36
    tools = _make_tools(tmp_path, "block", f"token={secret}\n")
    res = tools.run(["echo", "hi"], approved=True)
    assert not res.ok
    assert "Blocked by secret scan" in res.output
    assert "command output" in res.output.lower()


def test_run_command_output_no_secret_no_warning(tmp_path: Path):
    tools = _make_tools(tmp_path, "warn", "all good\n")
    res = tools.run(["echo", "hi"], approved=True)
    assert res.ok
    assert res.warning is None
    assert "all good" in res.output
