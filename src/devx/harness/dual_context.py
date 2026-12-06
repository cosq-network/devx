from __future__ import annotations

import platform
from typing import TYPE_CHECKING, Literal, cast

from devx.harness.backend import BackendToolResult, WorkspaceBackend
from devx.harness.local_backend import LocalWorkspaceBackend
from devx.harness.runtime import CancellationToken

if TYPE_CHECKING:
    from devx.harness.ssh_backend import SshWorkspaceBackend

DualContextScope = Literal["local", "remote", "auto"]


class DualWorkspaceBackend(WorkspaceBackend):
    """Dual-context backend managing local workstation and remote VPS workspaces."""

    def __init__(
        self,
        local_backend: LocalWorkspaceBackend,
        remote_backend: SshWorkspaceBackend | None = None,
        default_scope: DualContextScope = "auto",
    ):
        self.local_backend = local_backend
        self.remote_backend = remote_backend
        self._default_scope = default_scope

    @property
    def root(self) -> str:
        if self.target_scope == "remote" and self.remote_backend is not None:
            return self.remote_backend.root
        return str(self.local_backend.workspace)

    @property
    def is_remote(self) -> bool:
        return self.remote_backend is not None and self.target_scope == "remote"

    @property
    def target_scope(self) -> Literal["local", "remote"]:
        if self._default_scope == "local":
            return "local"
        if self._default_scope == "remote" and self.remote_backend is not None:
            return "remote"
        return "remote" if self.remote_backend is not None else "local"

    def set_default_scope(self, scope: DualContextScope) -> None:
        self._default_scope = scope

    def resolve_backend(self, path_or_scope: str | None = None, explicit_scope: str = "auto") -> tuple[WorkspaceBackend, str]:
        """Resolve which backend and normalized path to use.

        Returns (backend, stripped_path).
        """
        raw_path = (path_or_scope or "").strip()
        if raw_path.startswith("local:"):
            return self.local_backend, raw_path[len("local:"):].lstrip("/\\")
        if raw_path.startswith("remote:"):
            if self.remote_backend is None:
                raise RuntimeError("Remote SSH backend is not connected")
            return self.remote_backend, raw_path[len("remote:"):].lstrip("/\\")

        if explicit_scope == "local":
            return self.local_backend, raw_path
        if explicit_scope == "remote":
            if self.remote_backend is None:
                raise RuntimeError("Remote SSH backend is not connected")
            return self.remote_backend, raw_path

        # Auto fallback: use active target
        target = self.target_scope
        if target == "remote" and self.remote_backend is not None:
            return self.remote_backend, raw_path
        return self.local_backend, raw_path

    # ── WorkspaceBackend interface implementations ───────────────────────────

    def read_bytes(self, rel_path: str, max_bytes: int | None = None, scope: str = "auto") -> bytes:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.read_bytes(clean_path, max_bytes=max_bytes)

    def write_bytes(self, rel_path: str, data: bytes, scope: str = "auto") -> None:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        backend.write_bytes(clean_path, data)

    def exists(self, rel_path: str, scope: str = "auto") -> bool:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.exists(clean_path)

    def is_file(self, rel_path: str, scope: str = "auto") -> bool:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.is_file(clean_path)

    def is_dir(self, rel_path: str, scope: str = "auto") -> bool:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.is_dir(clean_path)

    def stat_size(self, rel_path: str, scope: str = "auto") -> int:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.stat_size(clean_path)

    def remove(self, rel_path: str, scope: str = "auto") -> bool:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.remove(clean_path)

    def list_dir(self, rel_path: str = ".", scope: str = "auto") -> list[str]:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.list_dir(clean_path)

    def walk_files(self, max_files: int = 200, code_exts: set[str] | None = None, scope: str = "auto") -> list[str]:
        backend, _ = self.resolve_backend(explicit_scope=scope)
        return backend.walk_files(max_files=max_files, code_exts=code_exts)

    def file_hash(self, rel_path: str, scope: str = "auto") -> str | None:
        backend, clean_path = self.resolve_backend(rel_path, explicit_scope=scope)
        return backend.file_hash(clean_path)

    def list_files(self, scope: str = "auto") -> list[str]:
        backend, _ = self.resolve_backend(explicit_scope=scope)
        list_files = getattr(backend, "list_files", None)
        if callable(list_files):
            return cast("list[str]", list_files())
        return backend.walk_files()

    def run_command(
        self,
        command: list[str] | str,
        timeout: float = 120.0,
        cancellation: CancellationToken | None = None,
        max_bytes: int = 50_000,
        scope: str = "auto",
    ) -> BackendToolResult:
        backend, _ = self.resolve_backend(explicit_scope=scope)
        # Remote backends dereference ``cancellation`` unconditionally, so never
        # forward ``None``.
        token = cancellation or CancellationToken()
        return backend.run_command(command, timeout=timeout, cancellation=token, max_bytes=max_bytes)

    def close(self) -> None:
        if self.remote_backend is not None:
            try:
                self.remote_backend.close()
            except Exception:
                pass
        self.local_backend.close()

    # ── Dual Context specific utilities ──────────────────────────────────────

    def get_dual_summary(self) -> str:
        local_path = str(self.local_backend.workspace.resolve())
        local_os = f"{platform.system()} {platform.release()}"
        if self.remote_backend is not None:
            remote_host = getattr(getattr(self.remote_backend, "config", None), "host", "remote")
            remote_user = getattr(getattr(self.remote_backend, "config", None), "username", "user")
            remote_path = getattr(getattr(self.remote_backend, "config", None), "remote_path", ".")
            remote_status = f"ssh://{remote_user}@{remote_host}/{remote_path}"
        else:
            remote_status = "<none (local-only mode)>"

        lines = [
            "=== DUAL WORKSPACE CONTEXT ===",
            f"Local Workspace:  {local_path} (OS: {local_os})",
            f"Remote Workspace: {remote_status}",
            f"Active Execution Target: {self.target_scope.upper()}",
            "Notes on scoped mentions:",
            "- Prefix with @local:<path> to read local reference files, docs, or plans.",
            "- Prefix with @remote:<path> to explicitly inspect remote server files.",
            "- Standard @<path> resolves against the active execution target.",
            "==============================",
        ]
        return "\n".join(lines)

    def discover_dual_files(self, max_files_each: int = 100) -> dict[str, list[str]]:
        local_list = self.local_backend.walk_files()[:max_files_each]
        result: dict[str, list[str]] = {
            "local": local_list,
            "remote": [],
        }
        if self.remote_backend is not None:
            try:
                list_files = getattr(self.remote_backend, "list_files", None)
                if callable(list_files):
                    result["remote"] = cast("list[str]", list_files())[:max_files_each]
                else:
                    result["remote"] = self.remote_backend.walk_files()[:max_files_each]
            except Exception:
                result["remote"] = []
        return result
