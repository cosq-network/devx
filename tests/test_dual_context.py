from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from devx.completion.parser import parse_file_mentions
from devx.harness.dual_context import DualWorkspaceBackend
from devx.harness.local_backend import LocalWorkspaceBackend
from devx.harness.sync import DualContextSyncEngine


def test_dual_workspace_backend_routing(tmp_path: Path):
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "local_file.txt").write_text("hello from local", encoding="utf-8")

    local_backend = LocalWorkspaceBackend(local_dir)
    mock_remote = MagicMock()
    mock_remote.is_remote = True
    mock_remote.read_bytes.return_value = b"hello from remote"
    mock_remote.exists.side_effect = lambda p: p in {"remote_file.txt", "/srv/app/remote_file.txt"}
    mock_remote.list_files.return_value = ["remote_file.txt"]
    mock_remote.config.host = "192.168.1.50"
    mock_remote.config.username = "ubuntu"
    mock_remote.config.remote_path = "/srv/app"

    dual = DualWorkspaceBackend(local_backend, mock_remote, default_scope="remote")

    # Target scope default is remote when connected
    assert dual.target_scope == "remote"

    # Explicit local: prefix routes to local_backend
    assert dual.read_bytes("local:local_file.txt") == b"hello from local"

    # Explicit remote: prefix routes to remote_backend
    assert dual.read_bytes("remote:remote_file.txt") == b"hello from remote"
    mock_remote.read_bytes.assert_called_with("remote_file.txt", max_bytes=None)

    # Auto fallback routes to remote (active target)
    dual.read_bytes("some_file.txt")
    mock_remote.read_bytes.assert_called_with("some_file.txt", max_bytes=None)

    # Change default scope to local
    dual.set_default_scope("local")
    assert dual.target_scope == "local"
    assert dual.read_bytes("local_file.txt") == b"hello from local"


def test_dual_workspace_summary_and_discovery(tmp_path: Path):
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "app.py").write_text("print('local')", encoding="utf-8")

    local_backend = LocalWorkspaceBackend(local_dir)
    mock_remote = MagicMock()
    mock_remote.config.host = "vps.example.com"
    mock_remote.config.username = "devx"
    mock_remote.config.remote_path = "/opt/project"
    mock_remote.list_files.return_value = ["server.py"]

    dual = DualWorkspaceBackend(local_backend, mock_remote)
    summary = dual.get_dual_summary()
    assert "DUAL WORKSPACE CONTEXT" in summary
    assert "vps.example.com" in summary
    assert "/opt/project" in summary

    files = dual.discover_dual_files()
    assert "app.py" in files["local"]
    assert "server.py" in files["remote"]


def test_dual_context_sync_engine(tmp_path: Path):
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "common.txt").write_bytes(b"line 1\nlocal line 2\n")
    (local_dir / "local_only.txt").write_bytes(b"local only content\n")

    remote_storage = {
        "common.txt": b"line 1\nremote line 2\n",
        "remote_only.txt": b"remote only content\n",
    }

    local_backend = LocalWorkspaceBackend(local_dir)
    mock_remote = MagicMock()
    mock_remote.is_remote = True
    mock_remote.read_bytes.side_effect = lambda p, max_bytes=1000000: remote_storage[p]
    mock_remote.write_bytes.side_effect = lambda p, data: remote_storage.update({p: data})
    mock_remote.list_files.return_value = list(remote_storage.keys())

    dual = DualWorkspaceBackend(local_backend, mock_remote)
    sync = DualContextSyncEngine(dual)

    # Diff file
    has_diff, diff_text = sync.diff_file("common.txt")
    assert has_diff is True
    assert "-local line 2" in diff_text
    assert "+remote line 2" in diff_text

    # Push file to remote
    assert sync.push_file("local_only.txt") is True
    assert remote_storage["local_only.txt"] == b"local only content\n"

    # Pull file from remote
    assert sync.pull_file("remote_only.txt") is True
    assert (local_dir / "remote_only.txt").read_text(encoding="utf-8") == "remote only content\n"

    # Diff all
    diffs = sync.diff_all()
    diff_map = dict(diffs)
    assert "common.txt" in diff_map


def test_parse_file_mentions_with_dual_context(tmp_path: Path):
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "local_doc.md").write_text("specs", encoding="utf-8")

    local_backend = LocalWorkspaceBackend(local_dir)
    mock_remote = MagicMock()
    mock_remote.is_remote = True
    mock_remote.exists.side_effect = lambda p: p in {"remote_doc.md"}

    dual = DualWorkspaceBackend(local_backend, mock_remote, default_scope="remote")

    text = "Please compare @local:local_doc.md with @remote:remote_doc.md and missing @local:missing.md"
    cleaned, files, missing = parse_file_mentions(text, workspace=local_dir, backend=dual)

    assert local_dir / "local_doc.md" in files
    assert Path("remote_doc.md") in files
    assert "local:missing.md" in missing
