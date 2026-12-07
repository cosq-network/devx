"""Tests for git_diff behavior in WorkspaceTools."""
from __future__ import annotations

from pathlib import Path

from devx.harness.backend import BackendToolResult, WorkspaceBackend
from devx.harness.permissions import PermissionPolicy
from devx.harness.tools import WorkspaceTools


class FakeBackend(WorkspaceBackend):
    def __init__(self, root: Path):
        self._root = str(root)
        self.last_cmd = None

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
        self.last_cmd = command
        return BackendToolResult(True, "diff --git ...", 0)

    def close(self):
        return None


def test_git_diff_calls_backend_with_approved_true_behavior(tmp_path: Path):
    policy = PermissionPolicy(tmp_path, approval_required=True)
    backend = FakeBackend(tmp_path)
    tools = WorkspaceTools(policy, backend=backend, secret_scan_mode="off")
    # git_diff should run (passes approved=True internally)
    res = tools.git_diff()
    assert res.ok
    assert backend.last_cmd is not None
    assert backend.last_cmd[0] == "git"
