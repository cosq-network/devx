from __future__ import annotations

import json
from unittest.mock import MagicMock, create_autospec

from devx.harness.backend import BackendToolResult
from devx.harness.remote_client import RemoteSessionClient
from devx.harness.remote_notifier import notify_os
from devx.harness.ssh_backend import SshWorkspaceBackend


def _backend_mock():
    # Autospec enforces the real ``run_command(command, timeout, cancellation,
    # max_bytes)`` contract, so a missing argument fails the test instead of
    # silently passing through a permissive MagicMock.
    return create_autospec(SshWorkspaceBackend, instance=True)


def test_list_remote_sessions():
    mock_backend = _backend_mock()
    fake_meta = [
        (
            {
                "session_id": "sess-1",
                "task": "build feature",
                "status": "running",
                "pid": 1234,
                "current_step": 2,
                "updated_at": "2026-11-16T15:00:00Z",
            },
            True,  # active
        ),
        (
            {
                "session_id": "sess-2",
                "task": "optimize db",
                "status": "completed",
                "pid": 5678,
                "current_step": 5,
                "updated_at": "2026-11-16T14:00:00Z",
            },
            False,  # inactive
        ),
    ]
    mock_backend.run_command.return_value = BackendToolResult(True, json.dumps(fake_meta), 0)

    client = RemoteSessionClient(mock_backend)
    sessions = client.list_sessions()

    assert len(sessions) == 2
    assert sessions[0].session_id == "sess-1"
    assert sessions[0].is_active is True
    assert sessions[0].status == "running"

    assert sessions[1].session_id == "sess-2"
    assert sessions[1].is_active is False
    assert sessions[1].status == "completed"


def test_get_events():
    mock_backend = _backend_mock()
    event_lines = (
        '{"type": "phase_start", "step": 1, "data": {"phase": "planning"}}\n'
        '{"type": "phase_end", "step": 1, "data": {"phase": "planning"}}\n'
    )
    mock_backend.run_command.return_value = BackendToolResult(True, event_lines, 0)

    client = RemoteSessionClient(mock_backend)
    events = client.get_events("sess-1", offset=0)

    assert len(events) == 2
    assert events[0]["type"] == "phase_start"
    assert events[1]["type"] == "phase_end"


def test_submit_approval_and_cancel():
    mock_backend = _backend_mock()
    mock_backend.run_command.return_value = BackendToolResult(True, "", 0)

    client = RemoteSessionClient(mock_backend)
    assert client.submit_approval("sess-1", True) is True

    # Test cancel
    fake_meta = [
        (
            {"session_id": "sess-1", "task": "task", "status": "running", "pid": 9999},
            True,
        )
    ]
    mock_backend.run_command.side_effect = [
        BackendToolResult(True, json.dumps(fake_meta), 0),
        BackendToolResult(True, "", 0),
    ]
    assert client.cancel_session("sess-1") is True


def test_notify_os(monkeypatch):
    # Mock subprocess.run inside remote_notifier specifically
    mock_run = MagicMock()
    mock_run.return_value.returncode = 0
    monkeypatch.setattr("devx.harness.remote_notifier.subprocess.run", mock_run)

    result = notify_os("DevX Task Complete", "All steps finished on remote VPS")
    assert result is True
    mock_run.assert_called_once()
