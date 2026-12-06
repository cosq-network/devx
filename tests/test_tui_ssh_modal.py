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
