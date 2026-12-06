from __future__ import annotations

import difflib
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from devx.harness.dual_context import DualWorkspaceBackend

SyncDirection = Literal["push", "pull"]


class DualContextSyncEngine:
    """Bidirectional file and diff synchronizer between local workspace and remote VPS."""

    def __init__(self, backend: DualWorkspaceBackend):
        self.backend = backend

    def diff_file(self, rel_path: str) -> tuple[bool, str]:
        """Compute unified diff between local version and remote version of rel_path.

        Returns (has_diff, unified_diff_text).
        """
        clean_path = rel_path.strip().lstrip("/\\")
        local_content = ""
        remote_content = ""

        try:
            local_bytes = self.backend.read_bytes(clean_path, scope="local")
            local_content = local_bytes.decode("utf-8", errors="replace")
        except (FileNotFoundError, OSError):
            local_content = ""

        try:
            remote_bytes = self.backend.read_bytes(clean_path, scope="remote")
            remote_content = remote_bytes.decode("utf-8", errors="replace")
        except (FileNotFoundError, OSError, RuntimeError):
            remote_content = ""

        if local_content == remote_content:
            return False, ""

        diff_lines = list(
            difflib.unified_diff(
                local_content.splitlines(keepends=True),
                remote_content.splitlines(keepends=True),
                fromfile=f"local:{clean_path}",
                tofile=f"remote:{clean_path}",
                n=3,
            )
        )
        return True, "".join(diff_lines)

    def diff_all(self, max_files: int = 100) -> list[tuple[str, str]]:
        """Find all files that differ between local and remote workspaces.

        Returns list of (rel_path, diff_text).
        """
        if self.backend.remote_backend is None:
            return []

        try:
            local_files = set(self.backend.list_files(scope="local"))
            remote_files = set(self.backend.list_files(scope="remote"))
        except Exception:
            return []

        all_candidates = sorted(local_files | remote_files)[:max_files]
        results: list[tuple[str, str]] = []

        for rel_path in all_candidates:
            # Skip hidden files and cache dirs
            parts = Path(rel_path).parts
            if any(p.startswith(".") or p in {"__pycache__", "node_modules", ".venv", "build", "dist"} for p in parts):
                continue

            has_diff, diff_text = self.diff_file(rel_path)
            if has_diff:
                results.append((rel_path, diff_text))

        return results

    def push_file(self, rel_path: str) -> bool:
        """Upload local file to remote VPS."""
        clean_path = rel_path.strip().lstrip("/\\")
        try:
            data = self.backend.read_bytes(clean_path, scope="local")
            self.backend.write_bytes(clean_path, data, scope="remote")
            return True
        except Exception:
            return False

    def pull_file(self, rel_path: str) -> bool:
        """Download remote VPS file to local workstation."""
        clean_path = rel_path.strip().lstrip("/\\")
        try:
            data = self.backend.read_bytes(clean_path, scope="remote")
            self.backend.write_bytes(clean_path, data, scope="local")
            return True
        except Exception:
            return False

    def sync_batch(self, paths: list[str], direction: SyncDirection) -> dict[str, bool]:
        """Synchronize a batch of files in the given direction."""
        results: dict[str, bool] = {}
        for path in paths:
            if direction == "push":
                results[path] = self.push_file(path)
            else:
                results[path] = self.pull_file(path)
        return results
