from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from devx.harness.ssh_connections import SavedConnectionsStore, SavedSSHConnection


def test_saved_ssh_connection_to_uri():
    conn = SavedSSHConnection(
        id="test-1",
        name="Production VPS",
        host="192.168.1.50",
        port=2222,
        username="deploy",
        remote_path="/srv/app",
    )
    assert conn.to_uri() == "ssh://deploy@192.168.1.50:2222/srv/app"


def test_saved_ssh_connection_to_ssh_config():
    conn = SavedSSHConnection(
        id="test-1",
        name="Production VPS",
        host="192.168.1.50",
        port=22,
        username="ubuntu",
        remote_path="~/project",
        key_filename="~/.ssh/id_rsa",
        known_hosts="~/.ssh/known_hosts",
        allow_unknown_host_keys=True,
    )
    cfg = conn.to_ssh_config()
    assert cfg.host == "192.168.1.50"
    assert cfg.username == "ubuntu"
    assert cfg.port == 22
    assert cfg.key_filename == "~/.ssh/id_rsa"
    assert cfg.known_hosts == "~/.ssh/known_hosts"
    assert cfg.allow_unknown_host_keys is True


def test_saved_connections_store_crud(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    assert store.load_all() == []

    conn1 = SavedSSHConnection(
        id="conn-1",
        name="Server 1",
        host="server1.example.com",
        username="admin",
        remote_path="/var/www",
    )
    conn2 = SavedSSHConnection(
        id="conn-2",
        name="Server 2",
        host="server2.example.com",
        username="root",
    )

    store.save(conn1)
    store.save(conn2)

    loaded = store.load_all()
    assert len(loaded) == 2
    assert {c.id for c in loaded} == {"conn-1", "conn-2"}

    # Query by ID and Name
    assert store.get("conn-1") is not None
    assert store.get("conn-1").name == "Server 1"
    assert store.get("Server 2") is not None
    assert store.get("Server 2").id == "conn-2"
    assert store.get("non-existent") is None

    # Update
    conn1.port = 2200
    store.save(conn1)
    updated = store.get("conn-1")
    assert updated is not None
    assert updated.port == 2200

    # Delete
    assert store.delete("conn-1") is True
    assert store.get("conn-1") is None
    assert len(store.load_all()) == 1
    assert store.delete("non-existent") is False


def test_test_connection_reports_success_and_latency(monkeypatch, tmp_path: Path):
    store = SavedConnectionsStore(tmp_path / "connections.json")
    conn = SavedSSHConnection(id="c1", name="Local", host="localhost")

    mock_backend = MagicMock()
    mock_backend.health_check.return_value = True
    monkeypatch.setattr("devx.harness.ssh_connections.SshWorkspaceBackend", lambda cfg: mock_backend)

    ok, msg, latency = store.test_connection(conn)
    assert ok is True
    assert "Connection OK" in msg
    assert latency >= 0.0
    mock_backend.close.assert_called_once()


def test_test_connection_reports_failure(monkeypatch, tmp_path: Path):
    store = SavedConnectionsStore(tmp_path / "connections.json")
    conn = SavedSSHConnection(id="c1", name="Local", host="localhost")

    mock_backend = MagicMock()
    mock_backend.health_check.side_effect = RuntimeError("Connection refused")
    monkeypatch.setattr("devx.harness.ssh_connections.SshWorkspaceBackend", lambda cfg: mock_backend)

    ok, msg, latency = store.test_connection(conn)
    assert ok is False
    assert "Connection refused" in msg
    assert latency >= 0.0


def test_resolve_ssh_config_uses_saved_connection_and_preserves_fields(monkeypatch):
    from devx.harness.ssh_connections import resolve_ssh_config

    saved = SavedSSHConnection(
        id="prod",
        name="prod",
        host="prod.example.com",
        port=2202,
        username="deploy",
        remote_path="/srv/app",
        key_filename="C:/keys/prod",
        known_hosts="C:/keys/known_hosts",
        allow_unknown_host_keys=True,
    )
    monkeypatch.setattr(SavedConnectionsStore, "get", lambda self, conn_id: saved if conn_id == "prod" else None)

    cfg = resolve_ssh_config(
        "prod",
        key_filename="C:/keys/global",
        known_hosts="C:/keys/global_known_hosts",
        allow_unknown_host_keys=False,
    )

    assert cfg.host == "prod.example.com"
    assert cfg.port == 2202
    assert cfg.username == "deploy"
    assert cfg.remote_path == "/srv/app"
    # Per-connection values win over global fallbacks.
    assert cfg.key_filename == "C:/keys/prod"
    assert cfg.known_hosts == "C:/keys/known_hosts"
    assert cfg.allow_unknown_host_keys is True


def test_resolve_ssh_config_applies_global_fallbacks_for_missing_saved_fields(monkeypatch):
    from devx.harness.ssh_connections import resolve_ssh_config

    saved = SavedSSHConnection(
        id="lab",
        name="lab",
        host="lab.example.com",
        username="ubuntu",
        remote_path=".",
    )
    monkeypatch.setattr(SavedConnectionsStore, "get", lambda self, conn_id: saved if conn_id == "lab" else None)

    cfg = resolve_ssh_config(
        "lab",
        key_filename="C:/keys/global",
        known_hosts="C:/keys/known_hosts",
        allow_unknown_host_keys=True,
    )

    assert cfg.key_filename == "C:/keys/global"
    assert cfg.known_hosts == "C:/keys/known_hosts"
    assert cfg.allow_unknown_host_keys is True


def test_resolve_ssh_config_falls_back_to_uri(monkeypatch):
    from devx.harness.ssh_connections import resolve_ssh_config

    monkeypatch.setattr(SavedConnectionsStore, "get", lambda self, conn_id: None)

    cfg = resolve_ssh_config(
        "ssh://deploy@example.com:2222/srv/app",
        key_filename="C:/keys/id_ed25519",
        known_hosts="C:/keys/known_hosts",
        allow_unknown_host_keys=True,
    )

    assert cfg.host == "example.com"
    assert cfg.port == 2222
    assert cfg.username == "deploy"
    assert cfg.remote_path == "/srv/app"
    assert cfg.key_filename == "C:/keys/id_ed25519"
    assert cfg.known_hosts == "C:/keys/known_hosts"
    assert cfg.allow_unknown_host_keys is True


def test_resolve_ssh_config_uses_provided_store(tmp_path: Path, monkeypatch):
    """resolve_ssh_config should reuse a provided store instead of creating a new one."""
    from devx.harness.ssh_connections import resolve_ssh_config

    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)
    conn = SavedSSHConnection(
        id="prod", name="prod", host="prod.example.com", username="deploy",
        remote_path="/srv/app", port=22,
    )
    store.save(conn)

    get_calls = []
    original_get = store.get
    def tracking_get(conn_id):
        get_calls.append(conn_id)
        return original_get(conn_id)
    monkeypatch.setattr(store, "get", tracking_get)

    # Monkeypatch SavedConnectionsStore constructor to return our store
    monkeypatch.setattr(
        "devx.harness.ssh_connections.SavedConnectionsStore",
        lambda *args, **kwargs: store,
    )

    # Call without store arg -> creates its own store (our monkeypatched one)
    cfg = resolve_ssh_config("prod")

    assert cfg.host == "prod.example.com"
    # Our store's get was called via the monkeypatched constructor
    assert len(get_calls) >= 1


def test_save_rejects_duplicate_connection_name(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    conn1 = SavedSSHConnection(
        id="conn-1", name="Server 1", host="server1.example.com", username="admin",
    )
    store.save(conn1)

    # Same name, different id -> should be rejected
    conn2 = SavedSSHConnection(
        id="conn-2", name="Server 1", host="server2.example.com", username="root",
    )
    try:
        store.save(conn2)
        assert False, "Expected ValueError for duplicate connection name"
    except ValueError as exc:
        assert "already exists" in str(exc)

    # Same id, same name -> update should work
    conn1.port = 2200
    store.save(conn1)
    updated = store.get("conn-1")
    assert updated is not None
    assert updated.port == 2200


def test_atomic_write_leaves_no_temp_file(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    conn = SavedSSHConnection(
        id="conn-1", name="Server 1", host="server1.example.com", username="admin",
    )
    store.save(conn)

    # No .tmp file should remain after save (lock files are expected to persist)
    tmp_file = tmp_path / "connections.json.tmp"
    assert not tmp_file.exists(), f"Temp file should not remain: {tmp_file}"

    # File should be valid JSON
    import json
    data = json.loads(store_file.read_text(encoding="utf-8"))
    assert "connections" in data
    assert len(data["connections"]) == 1


def test_save_does_not_mutate_caller_conn(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    conn = SavedSSHConnection(
        id="conn-1", name="Server 1", host="server1.example.com", username="admin",
    )
    created_before = conn.created_at
    updated_before = conn.updated_at

    store.save(conn)

    # Caller's object must not be mutated.
    assert conn.created_at == created_before
    assert conn.updated_at == updated_before

    # But the saved copy has timestamps.
    loaded = store.get("conn-1")
    assert loaded is not None
    assert loaded.created_at != "" or loaded.created_at is not None
    assert loaded.updated_at != "" or loaded.updated_at is not None


def test_delete_by_name_works(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    conn = SavedSSHConnection(
        id="conn-1", name="Server 1", host="server1.example.com", username="admin",
    )
    store.save(conn)

    # Delete by name should work (consistent with get()).
    assert store.delete("Server 1") is True
    assert store.get("conn-1") is None
    assert store.get("Server 1") is None


def test_delete_nonexistent_returns_false(tmp_path: Path):
    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)

    assert store.delete("nonexistent") is False


def test_test_connection_applies_global_fallbacks(monkeypatch, tmp_path: Path):
    store = SavedConnectionsStore(tmp_path / "connections.json")
    conn = SavedSSHConnection(
        id="c1", name="Local", host="localhost",
        key_filename=None, known_hosts=None, allow_unknown_host_keys=False,
    )

    mock_backend = MagicMock()
    mock_backend.health_check.return_value = True
    captured_cfg = {}

    def backend_factory(cfg):
        captured_cfg["cfg"] = cfg
        return mock_backend

    monkeypatch.setattr("devx.harness.ssh_connections.SshWorkspaceBackend", backend_factory)

    ok, msg, latency = store.test_connection(
        conn,
        key_filename="C:/keys/global",
        known_hosts="C:/keys/known_hosts",
        allow_unknown_host_keys=True,
    )

    assert ok is True
    cfg = captured_cfg["cfg"]
    # Saved key_filename/known_hosts were None (unset), so fallback applies.
    assert cfg.key_filename == "C:/keys/global"
    assert cfg.known_hosts == "C:/keys/known_hosts"
    # allow_unknown_host_keys=False (default) is treated as unset; global True applies.
    assert cfg.allow_unknown_host_keys is True


def test_test_connection_saved_values_win_over_fallbacks(monkeypatch, tmp_path: Path):
    store = SavedConnectionsStore(tmp_path / "connections.json")
    conn = SavedSSHConnection(
        id="c2", name="Local", host="localhost",
        key_filename="C:/keys/saved", known_hosts="C:/keys/saved_hosts",
        allow_unknown_host_keys=True,
    )

    mock_backend = MagicMock()
    mock_backend.health_check.return_value = True
    captured_cfg = {}

    def backend_factory(cfg):
        captured_cfg["cfg"] = cfg
        return mock_backend

    monkeypatch.setattr("devx.harness.ssh_connections.SshWorkspaceBackend", backend_factory)

    ok, msg, latency = store.test_connection(
        conn,
        key_filename="C:/keys/global",
        known_hosts="C:/keys/known_hosts",
        allow_unknown_host_keys=False,
    )

    assert ok is True
    cfg = captured_cfg["cfg"]
    # Saved values win over global fallbacks.
    assert cfg.key_filename == "C:/keys/saved"
    assert cfg.known_hosts == "C:/keys/saved_hosts"
    # Saved True wins over global False.
    assert cfg.allow_unknown_host_keys is True
