from __future__ import annotations

from unittest.mock import create_autospec

from devx.harness.backend import BackendToolResult
from devx.harness.remote_runner import deploy_remote_daemon, launch_remote_session
from devx.harness.ssh_backend import SshWorkspaceBackend


def _backend_mock():
    return create_autospec(SshWorkspaceBackend, instance=True)


def test_deploy_remote_daemon():
    mock_backend = _backend_mock()
    path = deploy_remote_daemon(mock_backend)
    assert path == ".devx/remote_daemon.py"
    mock_backend.write_bytes.assert_called_once()
    args = mock_backend.write_bytes.call_args[0]
    assert args[0] == ".devx/remote_daemon.py"
    assert b"RemoteDaemon" in args[1]


def test_launch_remote_session():
    mock_backend = _backend_mock()
    mock_backend.run_command.return_value = BackendToolResult(True, "49152\n", 0)

    session_id, pid = launch_remote_session(
        mock_backend,
        prompt="refactor tests",
        workspace_path="/srv/app",
        approve_all=True,
        max_iterations=5,
    )

    assert session_id
    assert pid == 49152
    mock_backend.run_command.assert_called_once()
    cmd = mock_backend.run_command.call_args[0][0]
    assert "setsid python3" in cmd
    assert ".devx/remote_daemon.py" in cmd
    assert "~/.devx/remote_daemon.py" not in cmd
    assert "--approve-all" in cmd
    assert "/srv/app" in cmd
    assert "refactor tests" in cmd


def test_launch_remote_session_error_handling():
    mock_backend = _backend_mock()
    mock_backend.run_command.return_value = BackendToolResult(False, "Permission denied", 1)

    import pytest
    with pytest.raises(RuntimeError, match="Failed to launch remote daemon"):
        launch_remote_session(mock_backend, "some task", workspace_path="/srv/app")
