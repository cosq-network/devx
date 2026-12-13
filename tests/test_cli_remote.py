"""Tests for the remote CLI subcommands."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

try:
    import typer
    from typer.testing import CliRunner
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]
    CliRunner = None  # type: ignore[assignment]


pytestmark = pytest.mark.skipif(typer is None, reason="CLI extra not installed")


def test_remote_help_smoke():
    from devx.cli.app import app

    runner = CliRunner()
    result = runner.invoke(app, ["remote", "--help"])
    assert result.exit_code == 0
    assert "remote" in result.output.lower() or "list" in result.output.lower()


def _backend_patch():
    backend = MagicMock()
    return backend, patch(
        "devx.harness.ssh_backend.SshWorkspaceBackend", return_value=backend
    )


def test_remote_list_uses_settings_when_no_option():
    from devx.cli.commands.remote import register_remote_commands

    settings = SimpleNamespace(remote_ssh="deploy@host:/srv/app")
    load_settings = MagicMock(return_value=settings)
    test_app = typer.Typer()
    register_remote_commands(test_app, load_settings)

    session = SimpleNamespace(
        session_id="abcdef123456",
        task="fix the bug",
        status="running",
        is_active=True,
        current_step=2,
        max_iterations=8,
    )
    with patch("devx.harness.ssh_backend.SshWorkspaceBackend"), patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=None
    ), patch(
        "devx.harness.ssh_backend.SshConfig.from_uri", return_value=MagicMock()
    ) as from_uri, patch(
        "devx.harness.remote_client.RemoteSessionClient"
    ) as client_cls:
        client_cls.return_value.list_sessions.return_value = [session]
        result = CliRunner().invoke(test_app, ["remote", "list"])

    load_settings.assert_called_once_with()
    from_uri.assert_called_once_with("deploy@host:/srv/app")
    assert result.exit_code == 0
    assert "RUNNING" in result.output
    assert "abcdef12" in result.output
    assert "fix the bug" in result.output


def test_remote_list_explicit_uri_and_empty():
    from devx.cli.app import app

    backend, backend_patch = _backend_patch()
    with backend_patch, patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=None
    ), patch("devx.harness.ssh_connections.SshConfig.from_uri") as from_uri, patch(
        "devx.harness.remote_client.RemoteSessionClient"
    ) as client_cls:
        client_cls.return_value.list_sessions.return_value = []
        result = CliRunner().invoke(app, ["remote", "list", "--remote", "user@host:/app"])

    from_uri.assert_called_once_with("user@host:/app")
    assert result.exit_code == 0
    assert "No sessions found" in result.output


def test_remote_launch_forwards_flags():
    from devx.cli.app import app

    backend, backend_patch = _backend_patch()
    with backend_patch, patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=None
    ), patch("devx.harness.ssh_connections.SshConfig.from_uri"), patch(
        "devx.harness.remote_runner.launch_remote_session", return_value=("session-1", 4242)
    ) as launch:
        result = CliRunner().invoke(
            app,
            [
                "remote",
                "launch",
                "do the thing",
                "--remote",
                "user@host:/app",
                "--approve-all",
                "--max-iterations",
                "3",
            ],
        )

    assert result.exit_code == 0
    assert "session-1" in result.output and "4242" in result.output
    launch.assert_called_once_with(
        backend, "do the thing", approve_all=True, max_iterations=3
    )


def test_remote_attach_shows_events():
    from devx.cli.app import app

    backend, backend_patch = _backend_patch()
    session = SimpleNamespace(
        session_id="abcdef123456", task="x", status="completed", is_active=False
    )
    events = [{"type": "step", "data": {"n": 1}}, {"type": "done", "data": "ok"}]
    with backend_patch, patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=None
    ), patch("devx.harness.ssh_connections.SshConfig.from_uri"), patch(
        "devx.harness.remote_client.RemoteSessionClient"
    ) as client_cls:
        client = client_cls.return_value
        client.get_session.return_value = session
        client.get_events.return_value = events
        result = CliRunner().invoke(
            app, ["remote", "attach", "abcdef123456", "--remote", "user@host:/app"]
        )

    assert result.exit_code == 0
    assert "Attached to session abcdef12" in result.output
    assert "Events (2):" in result.output
    assert "step" in result.output and "done" in result.output
    client.get_events.assert_called_once_with("abcdef123456")


def test_remote_attach_missing_session_exits_one():
    from devx.cli.app import app

    backend, backend_patch = _backend_patch()
    with backend_patch, patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=None
    ), patch("devx.harness.ssh_connections.SshConfig.from_uri"), patch(
        "devx.harness.remote_client.RemoteSessionClient"
    ) as client_cls:
        client_cls.return_value.get_session.return_value = None
        result = CliRunner().invoke(
            app, ["remote", "attach", "missing", "--remote", "user@host:/app"]
        )

    assert result.exit_code == 1
    assert "not found" in result.output


def test_remote_list_resolves_saved_connection_name():
    from devx.cli.app import app
    from devx.harness.ssh_connections import SavedSSHConnection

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
    backend = MagicMock()
    with patch("devx.harness.ssh_backend.SshWorkspaceBackend", return_value=backend) as backend_cls, patch(
        "devx.harness.ssh_connections.SavedConnectionsStore.get", return_value=saved
    ) as get_conn, patch(
        "devx.harness.ssh_connections.SshConfig.from_uri"
    ) as from_uri, patch(
        "devx.harness.remote_client.RemoteSessionClient"
    ) as client_cls:
        client_cls.return_value.list_sessions.return_value = []
        result = CliRunner().invoke(app, ["remote", "list", "--remote", "prod"])

    get_conn.assert_called_once_with("prod")
    from_uri.assert_not_called()
    assert result.exit_code == 0
    cfg = backend_cls.call_args.args[0]
    assert cfg.host == "prod.example.com"
    assert cfg.port == 2202
    assert cfg.username == "deploy"
    assert cfg.remote_path == "/srv/app"
    assert cfg.key_filename == "C:/keys/prod"
    assert cfg.known_hosts == "C:/keys/known_hosts"
    assert cfg.allow_unknown_host_keys is True


def test_remote_launch_resolves_saved_connection_name():
    from devx.cli.commands.remote import register_remote_commands
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    settings = SimpleNamespace(
        remote_ssh="",
        ssh_key_path="",
        ssh_known_hosts="",
        ssh_allow_unknown_keys=False,
    )
    load_settings = MagicMock(return_value=settings)
    test_app = typer.Typer()
    register_remote_commands(test_app, load_settings)

    backend = MagicMock()
    with patch("devx.harness.ssh_connections.resolve_ssh_config", return_value=MagicMock()) as resolve, patch(
        "devx.harness.ssh_backend.SshWorkspaceBackend", return_value=backend
    ), patch(
        "devx.harness.remote_runner.launch_remote_session", return_value=("session-1", 4242)
    ) as launch:
        result = CliRunner().invoke(
            test_app,
            [
                "remote",
                "launch",
                "do the thing",
                "--remote",
                "prod",
                "--approve-all",
                "--max-iterations",
                "3",
            ],
        )

    resolve.assert_called_once_with(
        "prod",
        key_filename=None,
        known_hosts=None,
        allow_unknown_host_keys=None,
    )
    assert result.exit_code == 0
    assert "session-1" in result.output and "4242" in result.output
    launch.assert_called_once_with(backend, "do the thing", approve_all=True, max_iterations=3)


def test_remote_attach_resolves_saved_connection_name():
    from devx.cli.commands.remote import register_remote_commands
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    settings = SimpleNamespace(
        remote_ssh="",
        ssh_key_path="",
        ssh_known_hosts="",
        ssh_allow_unknown_keys=False,
    )
    load_settings = MagicMock(return_value=settings)
    test_app = typer.Typer()
    register_remote_commands(test_app, load_settings)

    backend = MagicMock()
    session = MagicMock()
    session.session_id = "abcdef123456"
    session.status = "completed"
    events = [{"type": "step", "data": {"n": 1}}]
    client = MagicMock()
    client.get_session.return_value = session
    client.get_events.return_value = events

    with patch("devx.harness.ssh_connections.resolve_ssh_config", return_value=MagicMock()), patch(
        "devx.harness.ssh_backend.SshWorkspaceBackend", return_value=backend
    ), patch(
        "devx.harness.remote_client.RemoteSessionClient", return_value=client
    ):
        result = CliRunner().invoke(
            test_app, ["remote", "attach", "abcdef123456", "--remote", "prod"]
        )

    assert result.exit_code == 0
    assert "Attached to session abcdef12" in result.output
    client.get_events.assert_called_once_with("abcdef123456")
