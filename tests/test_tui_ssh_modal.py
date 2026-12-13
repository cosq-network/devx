from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from devx.harness.ssh_connections import SavedConnectionsStore, SavedSSHConnection
from devx.tui.app import DevTUI
from devx.tui.components.ssh_modal import (
    SSHConnectionManagerModal,
    SSHEditConnectionModal,
    SyncModal,
    RemoteSessionsModal,
)


@pytest.fixture
def mock_app(tmp_path: Path):
    app = DevTUI(session_id="test-ssh-session")
    app._workspace = tmp_path
    return app


def test_ssh_modal_instantiation(mock_app):
    modal = SSHConnectionManagerModal(mock_app)
    assert modal.app_ref == mock_app


def test_ssh_edit_modal_instantiation():
    conn = SavedSSHConnection(id="c1", name="Test", host="1.2.3.4")
    modal = SSHEditConnectionModal(connection=conn)
    assert modal.connection.id == "c1"


def test_sync_modal_instantiation(mock_app):
    modal = SyncModal(mock_app)
    assert modal.app_ref == mock_app


def test_remote_sessions_modal_instantiation(mock_app):
    modal = RemoteSessionsModal(mock_app)
    assert modal.app_ref == mock_app


def test_tui_action_open_ssh_manager(mock_app):
    mock_app.push_screen = MagicMock()
    mock_app.action_open_ssh_manager()
    mock_app.push_screen.assert_called_once()
    screen = mock_app.push_screen.call_args[0][0]
    assert isinstance(screen, SSHConnectionManagerModal)


def test_tui_workspace_display_dual_context(mock_app):
    mock_app._remote_ssh = "ubuntu@vps:/srv/app"
    mock_app._remote_backend = MagicMock()

    display = mock_app._workspace_display()
    assert "⇄" in display
    assert "ubuntu@vps:/srv/app" in display


def test_cli_ssh_list_command(monkeypatch, tmp_path: Path):
    from typer.testing import CliRunner
    from devx.cli.app import app

    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)
    store.save(SavedSSHConnection(id="prod", name="Production", host="prod.com"))
    monkeypatch.setattr("devx.harness.ssh_connections.SavedConnectionsStore", lambda *args, **kwargs: store)

    runner = CliRunner()
    result = runner.invoke(app, ["ssh", "list"])
    assert result.exit_code == 0
    assert "Production" in result.output
    assert "prod.com" in result.output


def test_cli_ssh_add_and_remove_command(monkeypatch, tmp_path: Path):
    from typer.testing import CliRunner
    from devx.cli.app import app

    store_file = tmp_path / "connections.json"
    store = SavedConnectionsStore(store_file)
    monkeypatch.setattr("devx.harness.ssh_connections.SavedConnectionsStore", lambda *args, **kwargs: store)

    runner = CliRunner()
    res_add = runner.invoke(app, ["ssh", "add", "my-server", "192.168.1.10", "--user", "admin", "--port", "2222"])
    assert res_add.exit_code == 0
    assert "Saved connection 'my-server'" in res_add.output

    res_remove = runner.invoke(app, ["ssh", "remove", "my-server"])
    assert res_remove.exit_code == 0
    assert "Removed SSH connection" in res_remove.output


def test_connect_remote_failure_preserves_existing_backend(monkeypatch, mock_app):
    from devx.tui.components.actions import ActionHandlers

    old_backend = MagicMock()
    mock_app._remote_backend = old_backend
    mock_app._remote_ssh = "old-host"
    mock_app._written = []
    mock_app._write = lambda text: mock_app._written.append(text)
    mock_app.update_workspace_status = lambda: None
    mock_app.query_one = MagicMock(return_value=MagicMock())

    settings = MagicMock()
    settings.ssh_key_path = ""
    settings.ssh_known_hosts = ""
    settings.ssh_allow_unknown_keys = False
    monkeypatch.setattr("devx.config.Settings.load", lambda: settings)
    monkeypatch.setattr("devx.harness.ssh_connections.resolve_ssh_config", lambda *a, **k: MagicMock())
    monkeypatch.setattr("devx.harness.ssh_backend.SshWorkspaceBackend", lambda cfg: (_ for _ in ()).throw(RuntimeError("boom")))

    ActionHandlers(mock_app).connect_remote("new-host:/tmp")

    assert mock_app._remote_backend is old_backend
    assert mock_app._remote_ssh == "old-host"
    old_backend.close.assert_not_called()
    assert any("Remote connection error" in m for m in mock_app._written)


def test_connect_remote_resolves_saved_name_and_swaps_backend(monkeypatch, mock_app):
    from devx.harness.ssh_backend import SshConfig
    from devx.tui.components.actions import ActionHandlers

    old_backend = MagicMock()
    new_backend = MagicMock()
    mock_app._remote_backend = old_backend
    mock_app._remote_ssh = "old-host"
    mock_app._written = []
    mock_app._write = lambda text: mock_app._written.append(text)
    mock_app.update_workspace_status = lambda: None
    mock_app.query_one = MagicMock(return_value=MagicMock())

    settings = MagicMock()
    settings.ssh_key_path = ""
    settings.ssh_known_hosts = ""
    settings.ssh_allow_unknown_keys = False
    monkeypatch.setattr("devx.config.Settings.load", lambda: settings)

    resolved_cfg = SshConfig(host="prod.example.com", username="deploy", port=2202, remote_path="/srv/app", key_filename="C:/keys/prod")
    resolve_mock = MagicMock(return_value=resolved_cfg)
    monkeypatch.setattr("devx.harness.ssh_connections.resolve_ssh_config", resolve_mock)
    monkeypatch.setattr("devx.harness.ssh_backend.SshWorkspaceBackend", lambda cfg: new_backend)

    ActionHandlers(mock_app).connect_remote("prod")

    resolve_mock.assert_called_once_with(
        "prod",
        key_filename=None,
        known_hosts=None,
        allow_unknown_host_keys=None,
    )
    assert mock_app._remote_backend is new_backend
    assert mock_app._remote_ssh == "prod"
    old_backend.close.assert_called_once()
    new_backend.ensure_connected.assert_called_once()
    assert any("Connected remote SSH workspace" in m for m in mock_app._written)


def test_connect_remote_ensure_connected_failure_closes_new_backend(monkeypatch, mock_app):
    """If ensure_connected raises, the new backend is closed and old one kept."""
    from devx.harness.ssh_backend import SshConfig
    from devx.tui.components.actions import ActionHandlers

    old_backend = MagicMock()
    new_backend = MagicMock()
    new_backend.ensure_connected.side_effect = ConnectionError("host unreachable")
    mock_app._remote_backend = old_backend
    mock_app._remote_ssh = "old-host"
    mock_app._written = []
    mock_app._write = lambda text: mock_app._written.append(text)
    mock_app.update_workspace_status = lambda: None
    mock_app.query_one = MagicMock(return_value=MagicMock())

    settings = MagicMock()
    settings.ssh_key_path = ""
    settings.ssh_known_hosts = ""
    settings.ssh_allow_unknown_keys = False
    monkeypatch.setattr("devx.config.Settings.load", lambda: settings)

    resolved_cfg = SshConfig(host="prod.example.com", username="deploy", port=2202, remote_path="/srv/app")
    monkeypatch.setattr("devx.harness.ssh_connections.resolve_ssh_config", lambda *a, **k: resolved_cfg)
    monkeypatch.setattr("devx.harness.ssh_backend.SshWorkspaceBackend", lambda cfg: new_backend)

    ActionHandlers(mock_app).connect_remote("prod")

    # Old backend preserved
    assert mock_app._remote_backend is old_backend
    assert mock_app._remote_ssh == "old-host"
    old_backend.close.assert_not_called()
    # New backend closed to avoid leaking the partially-established connection
    new_backend.close.assert_called_once()
    assert any("Remote connection error" in m for m in mock_app._written)


def test_refresh_connections_clears_stale_selection_when_empty(mock_app):
    modal = SSHConnectionManagerModal(mock_app)
    modal.selected_conn = SavedSSHConnection(id="old", name="old", host="h")
    modal.store = MagicMock()
    modal.store.load_all.return_value = []

    list_view = MagicMock()
    details = MagicMock()

    def fake_query_one(selector, cls=None):
        if selector == "#connections-list":
            return list_view
        if selector == "#details-text":
            return details
        raise AssertionError(selector)

    modal.query_one = fake_query_one
    modal._refresh_connections()

    assert modal.selected_conn is None
    details.update.assert_called_once()
    assert "No saved SSH connections" in details.update.call_args.args[0]
