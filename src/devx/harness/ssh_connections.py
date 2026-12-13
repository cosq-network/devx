from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from devx.harness.ssh_backend import SshConfig, SshWorkspaceBackend


@dataclass
class SavedSSHConnection:
    id: str
    name: str
    host: str
    port: int = 22
    username: str = "root"
    remote_path: str = "."
    key_filename: str | None = None
    known_hosts: str | None = None
    allow_unknown_host_keys: bool = False
    created_at: str = ""
    updated_at: str = ""

    def to_uri(self) -> str:
        clean_path = self.remote_path.lstrip("/") or "."
        return f"ssh://{self.username}@{self.host}:{self.port}/{clean_path}"

    def to_ssh_config(self) -> SshConfig:
        return SshConfig(
            host=self.host,
            username=self.username,
            port=self.port,
            key_filename=self.key_filename,
            remote_path=self.remote_path,
            known_hosts=self.known_hosts,
            allow_unknown_host_keys=self.allow_unknown_host_keys,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SavedSSHConnection:
        return cls(
            id=str(data.get("id") or str(uuid.uuid4())[:8]),
            name=str(data.get("name") or "Unnamed Connection"),
            host=str(data.get("host") or "localhost"),
            port=int(data.get("port", 22)),
            username=str(data.get("username") or "root"),
            remote_path=str(data.get("remote_path") or "."),
            key_filename=str(data.get("key_filename")) if data.get("key_filename") else None,
            known_hosts=str(data.get("known_hosts")) if data.get("known_hosts") else None,
            allow_unknown_host_keys=bool(data.get("allow_unknown_host_keys", False)),
            created_at=str(data.get("created_at") or datetime.now(UTC).isoformat()),
            updated_at=str(data.get("updated_at") or datetime.now(UTC).isoformat()),
        )


def resolve_ssh_config(
    target: str,
    *,
    key_filename: str | None = None,
    known_hosts: str | None = None,
    allow_unknown_host_keys: bool | None = None,
) -> SshConfig:
    """Resolve a saved connection name/ID or an SSH URI into an ``SshConfig``.

    Saved connections keep their own stored auth/host-key settings. Global
    fallbacks are applied only for fields the saved connection left unset.
    URI targets receive the provided fallbacks (typically global settings).
    """
    saved = SavedConnectionsStore().get(target)
    if saved is not None:
        cfg = saved.to_ssh_config()
        if key_filename and not cfg.key_filename:
            cfg = replace(cfg, key_filename=key_filename)
        if known_hosts and not cfg.known_hosts:
            cfg = replace(cfg, known_hosts=known_hosts)
        if allow_unknown_host_keys and not cfg.allow_unknown_host_keys:
            cfg = replace(cfg, allow_unknown_host_keys=True)
        return cfg

    cfg = SshConfig.from_uri(target)
    if key_filename:
        cfg = replace(cfg, key_filename=key_filename)
    if known_hosts:
        cfg = replace(cfg, known_hosts=known_hosts)
    if allow_unknown_host_keys:
        cfg = replace(cfg, allow_unknown_host_keys=True)
    return cfg


class SavedConnectionsStore:
    """Persistent storage for saved SSH connections in ~/.devx/connections.json."""

    def __init__(self, path: Path | None = None):
        if path is None:
            # Honour the same override used for ``Settings.connections_json`` so
            # the configured path is not silently ignored.
            override = os.environ.get("DEVX_CONNECTIONS_JSON")
            self.path = (
                Path(override).expanduser()
                if override
                else Path.home() / ".devx" / "connections.json"
            )
        else:
            self.path = Path(path).expanduser()

    def _read_data(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            content = json.loads(self.path.read_text(encoding="utf-8"))
            raw_list: list[Any] = []
            if isinstance(content, dict) and "connections" in content:
                value = cast("Any", content["connections"])
                raw_list = cast("list[Any]", value) if isinstance(value, list) else []
            elif isinstance(content, list):
                raw_list = cast("list[Any]", content)
            return [item for item in raw_list if isinstance(item, dict)]
        except (OSError, ValueError):
            return []

    def _write_data(self, connections: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"connections": connections}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load_all(self) -> list[SavedSSHConnection]:
        items = self._read_data()
        return [SavedSSHConnection.from_dict(item) for item in items]

    def get(self, conn_id: str) -> SavedSSHConnection | None:
        all_conns = self.load_all()
        for conn in all_conns:
            if conn.id == conn_id or conn.name == conn_id:
                return conn
        return None

    def save(self, conn: SavedSSHConnection) -> None:
        now = datetime.now(UTC).isoformat()
        if not conn.created_at:
            conn.created_at = now
        conn.updated_at = now

        items = self._read_data()
        updated = False
        new_items: list[dict[str, Any]] = []
        for item in items:
            if item.get("id") == conn.id:
                new_items.append(conn.to_dict())
                updated = True
            else:
                new_items.append(item)
        if not updated:
            new_items.append(conn.to_dict())
        self._write_data(new_items)

    def delete(self, conn_id: str) -> bool:
        items = self._read_data()
        initial_count = len(items)
        new_items = [item for item in items if item.get("id") != conn_id and item.get("name") != conn_id]
        if len(new_items) != initial_count:
            self._write_data(new_items)
            return True
        return False

    def test_connection(self, conn: SavedSSHConnection) -> tuple[bool, str, float]:
        """Test SSH connectivity and measure latency in milliseconds."""
        cfg = conn.to_ssh_config()
        backend = SshWorkspaceBackend(cfg)
        start = time.perf_counter()
        try:
            # ``health_check`` returns a single bool; it does not report a
            # diagnostic string.
            ok = backend.health_check()
            latency = (time.perf_counter() - start) * 1000.0
            if ok:
                return True, "Connection OK", round(latency, 2)
            return False, "Health check failed (workspace unreachable)", round(latency, 2)
        except Exception as exc:
            latency = (time.perf_counter() - start) * 1000.0
            return False, str(exc), round(latency, 2)
        finally:
            try:
                backend.close()
            except Exception:
                pass
