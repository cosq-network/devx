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
