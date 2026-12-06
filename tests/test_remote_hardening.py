from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from devx.harness.backend import BackendToolResult
from devx.harness.remote_client import (
    InvalidRemoteSessionId,
    RemoteSessionClient,
    is_valid_session_id,
    validate_session_id,
)
from devx.harness.remote_daemon import RemoteDaemon
from devx.harness.ssh_backend import SshWorkspaceBackend


def _backend_mock():
    return create_autospec(SshWorkspaceBackend, instance=True)


@pytest.mark.parametrize(
    "session_id",
    [
        "",
        ".",
        "..",
        "../evil",
        "/etc/passwd",
        "a/b",
        "a\\b",
        ".hidden",
        "a b",
        "a\nb",
        "a;rm -rf /",
        "sess-1\n",
        "-rf",
    ],
)
def test_session_id_validation_rejects_unsafe_values(session_id: str):
    assert is_valid_session_id(session_id) is False
    with pytest.raises(InvalidRemoteSessionId):
        validate_session_id(session_id)


@pytest.mark.parametrize("session_id", ["sess-1", "a..b", "ABC_123.xyz", "0" * 128])
def test_session_id_validation_accepts_safe_values(session_id: str):
    assert is_valid_session_id(session_id) is True
    assert validate_session_id(session_id) == session_id


@pytest.mark.parametrize(
    "method,args",
    [
        ("get_session", ("../evil",)),
        ("get_events", ("../evil",)),
        ("submit_approval", ("../evil", True)),
        ("cancel_session", ("../evil",)),
        ("get_logs", ("../evil",)),
    ],
)
def test_client_rejects_unsafe_session_ids_before_running_commands(method: str, args: tuple[object, ...]):
    backend = _backend_mock()
    client = RemoteSessionClient(backend)

    with pytest.raises(InvalidRemoteSessionId):
        getattr(client, method)(*args)

    backend.run_command.assert_not_called()


def test_list_sessions_skips_unsafe_ids_and_normalizes_values():
    backend = _backend_mock()
    fake_meta = [
        (
            {
                "session_id": "../escape",
                "task": "malicious",
                "status": "running",
                "pid": 1,
            },
            True,
        ),
        (
            {
                "session_id": "sess-1",
                "task": "ok",
                "status": "running",
                "pid": "1234",
                "tokens": {"prompt": "3", "completion": 4, "total": None},
                "error": 42,
            },
            True,
        ),
    ]
    backend.run_command.return_value = BackendToolResult(True, json.dumps(fake_meta), 0)

    sessions = RemoteSessionClient(backend).list_sessions()

    assert [s.session_id for s in sessions] == ["sess-1"]
    assert sessions[0].pid == 1234
    assert sessions[0].tokens == {"prompt": 3, "completion": 4, "total": 0}
    assert sessions[0].error is None


def test_get_session_resolves_exact_and_unique_prefixes_only():
    backend = _backend_mock()
    fake_meta = [
        ({"session_id": "sess-1-aaa", "task": "one", "status": "running", "pid": 1}, True),
        ({"session_id": "sess-2-bbb", "task": "two", "status": "running", "pid": 2}, True),
    ]
    backend.run_command.return_value = BackendToolResult(True, json.dumps(fake_meta), 0)
    client = RemoteSessionClient(backend)

    exact = client.get_session("sess-1-aaa")
    assert exact is not None
    assert exact.session_id == "sess-1-aaa"

    prefix = client.get_session("sess-1")
    assert prefix is not None
    assert prefix.session_id == "sess-1-aaa"

    assert client.get_session("sess-") is None


def test_submit_approval_writes_atomically_and_never_coerces_strings():
    backend = _backend_mock()
    backend.run_command.return_value = BackendToolResult(True, "", 0)
    client = RemoteSessionClient(backend)

    assert client.submit_approval("sess-1", True) is True
    cmd = backend.run_command.call_args[0][0]

    assert "umask 077" in cmd
    assert "mktemp" in cmd
    assert "mv -f" in cmd
    assert "chmod 600" in cmd
    assert ".approval.json" in cmd
    assert "cat <<" not in cmd
    assert '"approved": true' in cmd

    assert client.submit_approval("sess-1", "false") is True  # type: ignore[arg-type]
    cmd = backend.run_command.call_args[0][0]
    assert '"approved": false' in cmd


def test_cancel_session_rejects_missing_or_invalid_pid():
    for pid in (0, -5, "not-a-pid"):
        backend = _backend_mock()
        fake_meta = [
            (
                {
                    "session_id": "sess-1",
                    "task": "task",
                    "status": "running",
                    "pid": pid,
                },
                True,
            )
        ]
        backend.run_command.return_value = BackendToolResult(True, json.dumps(fake_meta), 0)

        assert RemoteSessionClient(backend).cancel_session("sess-1") is False
        # Only the list_sessions call ran; no kill command was issued.
        assert backend.run_command.call_count == 1


def test_cancel_session_refuses_terminal_status():
    backend = _backend_mock()
    fake_meta = [
        (
            {
                "session_id": "sess-1",
                "task": "task",
                "status": "completed",
                "pid": 1234,
            },
            True,
        )
    ]
    backend.run_command.return_value = BackendToolResult(True, json.dumps(fake_meta), 0)

    assert RemoteSessionClient(backend).cancel_session("sess-1") is False
    assert backend.run_command.call_count == 1


def _daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RemoteDaemon:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return RemoteDaemon(session_id="sess-1", task="do work", workspace=tmp_path)


def test_daemon_rejects_unsafe_session_id(tmp_path: Path):
    with pytest.raises(ValueError, match="Invalid remote session id"):
        RemoteDaemon(session_id="../escape", task="task", workspace=tmp_path)


def test_daemon_rejects_invalid_max_iterations(tmp_path: Path):
    with pytest.raises(ValueError, match="max_iterations"):
        RemoteDaemon(session_id="sess-1", task="task", workspace=tmp_path, max_iterations=0)


def test_daemon_accepts_boolean_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    daemon = _daemon(tmp_path, monkeypatch)
    daemon.approval_path.write_text(json.dumps({"approved": True}), encoding="utf-8")

    assert daemon.wait_for_approval("write", "src/main.py", timeout=1.0, poll_interval=0.01) is True
    assert daemon.status == "running"
    assert daemon.approval_path.exists() is False

    events = [
        json.loads(line)
        for line in daemon.events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(event["type"] == "approval_received" for event in events)


def test_daemon_rejects_non_boolean_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    daemon = _daemon(tmp_path, monkeypatch)
    daemon.approval_path.write_text(json.dumps({"approved": "false"}), encoding="utf-8")

    assert daemon.wait_for_approval("write", "src/main.py", timeout=0.05, poll_interval=0.01) is False

    events = [
        json.loads(line)
        for line in daemon.events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(event["type"] == "approval_invalid" for event in events)


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs extra privileges on Windows")
def test_daemon_rejects_symlinked_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    daemon = _daemon(tmp_path, monkeypatch)
    target = tmp_path / "secret.json"
    target.write_text(json.dumps({"approved": True}), encoding="utf-8")
    os.symlink(target, daemon.approval_path)

    assert daemon.wait_for_approval("write", "src/main.py", timeout=0.05, poll_interval=0.01) is False
    assert target.exists() is True

    events = [
        json.loads(line)
        for line in daemon.events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(event["type"] == "approval_rejected" for event in events)
