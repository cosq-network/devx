from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, RichLog, Static

from devx.harness.ssh_connections import SavedConnectionsStore, SavedSSHConnection

if TYPE_CHECKING:
    from devx.harness.remote_client import RemoteSessionInfo
    from devx.tui.app import DevTUI


class SSHEditConnectionModal(ModalScreen[None]):
    """Modal dialog for creating or editing a saved SSH connection."""

    DEFAULT_CSS = """
    SSHEditConnectionModal {
        align: center middle;
    }
    #ssh-edit-dialog {
        width: 70;
        height: auto;
        padding: 1 2;
        background: #1c1c1c;
        border: round #bdbdbd;
    }
    .form-field {
        margin-bottom: 1;
    }
    """

    BINDINGS = [Binding("escape", "dismiss_modal", "Close")]

    def __init__(self, connection: SavedSSHConnection | None = None, on_saved: Callable[[SavedSSHConnection], None] | None = None):
        super().__init__()
        self.connection = connection
        self.on_saved = on_saved

    def compose(self) -> ComposeResult:
        title = "Edit SSH Connection" if self.connection else "New SSH Connection"
        with Vertical(id="ssh-edit-dialog"):
            yield Label(title, id="dialog-title")
            yield Label("Name / Label:")
            yield Input(value=self.connection.name if self.connection else "", placeholder="e.g. Production VPS", id="conn-name", classes="form-field")
            yield Label("Host:")
            yield Input(value=self.connection.host if self.connection else "", placeholder="192.168.1.50 or host alias", id="conn-host", classes="form-field")
            yield Label("Port:")
            yield Input(value=str(self.connection.port) if self.connection else "22", placeholder="22", id="conn-port", classes="form-field")
            yield Label("Username:")
            yield Input(value=self.connection.username if self.connection else "root", placeholder="ubuntu", id="conn-user", classes="form-field")
            yield Label("Remote Workspace Path:")
            yield Input(value=self.connection.remote_path if self.connection else ".", placeholder="/srv/app or .", id="conn-path", classes="form-field")
            yield Label("SSH Key Path (optional):")
            yield Input(value=self.connection.key_filename or "" if self.connection else "", placeholder="~/.ssh/id_ed25519", id="conn-key", classes="form-field")
            with Horizontal(classes="dialog-actions"):
                yield Button("Save", id="save-btn")
                yield Button("Cancel", id="cancel-btn")

    def action_dismiss_modal(self) -> None:
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel-btn":
            self.dismiss()
        elif event.button.id == "save-btn":
            name = self.query_one("#conn-name", Input).value.strip() or "Unnamed"
            host = self.query_one("#conn-host", Input).value.strip() or "localhost"
            try:
                port = int(self.query_one("#conn-port", Input).value.strip())
            except ValueError:
                port = 22
            username = self.query_one("#conn-user", Input).value.strip() or "root"
            remote_path = self.query_one("#conn-path", Input).value.strip() or "."
            key_raw = self.query_one("#conn-key", Input).value.strip()
            key_filename = key_raw if key_raw else None

            if self.connection is not None:
                # Preserve fields that are not editable in this form (known
                # hosts policy, timestamps, stable id) instead of dropping them.
                saved = replace(
                    self.connection,
                    name=name,
                    host=host,
                    port=port,
                    username=username,
                    remote_path=remote_path,
                    key_filename=key_filename,
                )
            else:
                conn_id = name.lower().replace(" ", "-")
                saved = SavedSSHConnection(
                    id=conn_id,
                    name=name,
                    host=host,
                    port=port,
                    username=username,
                    remote_path=remote_path,
                    key_filename=key_filename,
                )
            store = SavedConnectionsStore()
            store.save(saved)
            if callable(self.on_saved):
                self.on_saved(saved)
            self.dismiss()


class SSHConnectionManagerModal(ModalScreen[None]):
    """Management panel for saved SSH connections and remote sessions."""

    DEFAULT_CSS = """
    SSHConnectionManagerModal {
        align: center middle;
    }
    #ssh-manager-dialog {
        width: 86;
        height: 30;
        padding: 1 2;
        background: #181818;
        border: round #bdbdbd;
    }
    #ssh-manager-content {
        height: 1fr;
    }
    #connections-list {
        width: 38;
        height: 100%;
        border: solid #303030;
        background: #111111;
    }
    #connection-details-panel {
        width: 1fr;
        height: 100%;
        padding: 1 2;
        background: #1a1a1a;
    }
    #details-text {
        color: #d0d0d0;
    }
    #ssh-actions-bar {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    #ssh-actions-bar Button {
        margin: 0 1;
    }
    """

    BINDINGS = [
        Binding("escape", "dismiss_modal", "Close"),
        Binding("ctrl+s", "dismiss_modal", "Close", show=False),
    ]

    def __init__(self, app_ref: DevTUI):
        super().__init__()
        self.app_ref = app_ref
        self.store = SavedConnectionsStore()
        self.connections: list[SavedSSHConnection] = []
        self.selected_conn: SavedSSHConnection | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="ssh-manager-dialog"):
            yield Label("SSH Connection Manager • Dual Context & Remote Execution", id="dialog-title")
            with Horizontal(id="ssh-manager-content"):
                yield ListView(id="connections-list")
                with Vertical(id="connection-details-panel"):
                    yield Label("Connection Details:", id="details-header")
                    yield Static("Select a connection to view details.", id="details-text")
            with Horizontal(id="ssh-actions-bar"):
                yield Button("Connect (Dual)", id="btn-connect")
                yield Button("Disconnect", id="btn-disconnect")
                yield Button("New", id="btn-new")
                yield Button("Edit", id="btn-edit")
                yield Button("Test", id="btn-test")
                yield Button("Sync", id="btn-sync")
                yield Button("Sessions", id="btn-sessions")
                yield Button("Delete", id="btn-delete")
                yield Button("Close", id="btn-close")

    def on_mount(self) -> None:
        self._refresh_connections()

    def action_dismiss_modal(self) -> None:
        self.dismiss()

    def _refresh_connections(self) -> None:
        self.connections = self.store.load_all()
        list_view = self.query_one("#connections-list", ListView)
        list_view.clear()

        active_remote = getattr(self.app_ref, "_remote_ssh", "")
        for conn in self.connections:
            is_active = active_remote and (conn.host in active_remote or conn.name == active_remote)
            badge = "🟢 " if is_active else "⚪ "
            item = ListItem(Label(f"{badge}{conn.name}"), id=f"item-{conn.id}")
            list_view.append(item)

        if not self.connections:
            self.selected_conn = None
            self.query_one("#details-text", Static).update("No saved SSH connections. Use New to add one.")
            return

        selected_id = self.selected_conn.id if self.selected_conn is not None else None
        next_conn = next((c for c in self.connections if c.id == selected_id), self.connections[0])
        self._select_connection(next_conn)

    def _select_connection(self, conn: SavedSSHConnection) -> None:
        self.selected_conn = conn
        details = self.query_one("#details-text", Static)
        text = [
            f"[bold]{conn.name}[/bold]",
            f"Host: [cyan]{conn.host}:{conn.port}[/cyan]",
            f"User: {conn.username}",
            f"Remote Path: [green]{conn.remote_path}[/green]",
            f"Key File: {conn.key_filename or '<agent / default>'}",
            f"URI: {conn.to_uri()}",
        ]
        active_remote = getattr(self.app_ref, "_remote_ssh", "")
        if active_remote and (conn.host in active_remote or conn.name == active_remote):
            text.append("\n[bold green]● Active Dual Context Connected[/bold green]")
        details.update("\n".join(text))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if not event.item or not event.item.id:
            return
        conn_id = event.item.id.removeprefix("item-")
        conn = self.store.get(conn_id)
        if conn:
            self._select_connection(conn)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-close":
            self.dismiss()
        elif btn_id == "btn-new":
            self.app_ref.push_screen(SSHEditConnectionModal(on_saved=lambda _: self._refresh_connections()))
        elif btn_id == "btn-edit" and self.selected_conn:
            self.app_ref.push_screen(
                SSHEditConnectionModal(connection=self.selected_conn, on_saved=lambda _: self._refresh_connections())
            )
        elif btn_id == "btn-delete" and self.selected_conn:
            self.store.delete(self.selected_conn.id)
            self._refresh_connections()
        elif btn_id == "btn-connect" and self.selected_conn:
            # Pass the saved connection id so connect_remote resolves the full
            # stored config (key/known_hosts/allow_unknown_host_keys) instead of
            # losing per-connection settings via a bare URI.
            self.app_ref.actions.connect_remote(self.selected_conn.id)
            self._refresh_connections()
            self.dismiss()
        elif btn_id == "btn-disconnect":
            self.app_ref.actions.disconnect_remote()
            self._refresh_connections()
        elif btn_id == "btn-test" and self.selected_conn:
            details = self.query_one("#details-text", Static)
            details.update("Testing connection...")
            self._test_connection(self.selected_conn)
        elif btn_id == "btn-sync":
            if getattr(self.app_ref, "_remote_backend", None) is None:
                details = self.query_one("#details-text", Static)
                details.update("[bold red]Please connect to a remote host first before syncing.[/bold red]")
            else:
                self.app_ref.push_screen(SyncModal(self.app_ref))
        elif btn_id == "btn-sessions":
            if getattr(self.app_ref, "_remote_backend", None) is None:
                details = self.query_one("#details-text", Static)
                details.update("[bold red]Please connect to a remote host first to browse sessions.[/bold red]")
            else:
                self.app_ref.push_screen(RemoteSessionsModal(self.app_ref))

    @work(thread=True, exclusive=True, group="ssh-test")
    def _test_connection(self, conn: SavedSSHConnection) -> None:
        """Run the connection probe off the UI thread."""
        ok, msg, latency = self.store.test_connection(conn)
        self.app_ref.call_from_thread(self._show_test_result, conn, ok, msg, latency)

    def _show_test_result(self, conn: SavedSSHConnection, ok: bool, msg: str, latency: float) -> None:
        if not self.is_mounted:
            return
        # Ignore a stale result if the user selected another connection.
        if self.selected_conn is None or self.selected_conn.id != conn.id:
            return
        badge = "[bold green]PASS[/bold green]" if ok else "[bold red]FAIL[/bold red]"
        self.query_one("#details-text", Static).update(
            f"Connection Test: {badge}\n{msg}\nLatency: {latency} ms"
        )


class SyncModal(ModalScreen[None]):
    """Dialog for inspecting file differences and synchronizing between local and remote."""

    DEFAULT_CSS = """
    SyncModal {
        align: center middle;
    }
    #sync-dialog {
        width: 86;
        height: 28;
        padding: 1 2;
        background: #181818;
        border: round #bdbdbd;
    }
    #diff-preview {
        height: 1fr;
        border: solid #333333;
        background: #111111;
    }
    #sync-actions {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    """

    BINDINGS = [Binding("escape", "dismiss_modal", "Close")]

    def __init__(self, app_ref: DevTUI):
        super().__init__()
        self.app_ref = app_ref
        self._diff_paths: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="sync-dialog"):
            yield Label("Dual Context File Synchronizer (Local ⇄ Remote)", id="dialog-title")
            yield Static("Scanning for differences...", id="sync-status")
            yield RichLog(id="diff-preview", markup=True, highlight=True)
            with Horizontal(id="sync-actions"):
                yield Button("Push to Remote (Local -> VPS)", id="btn-push")
                yield Button("Pull to Local (VPS -> Local)", id="btn-pull")
                yield Button("Refresh", id="btn-refresh")
                yield Button("Close", id="btn-close")

    def on_mount(self) -> None:
        self._load_diffs()

    def action_dismiss_modal(self) -> None:
        self.dismiss()

    @work(thread=True, exclusive=True, group="sync-diff")
    def _load_diffs(self) -> None:
        """Scan for differences off the UI thread (SFTP calls can be slow)."""
        from devx.harness.dual_context import DualWorkspaceBackend
        from devx.harness.local_backend import LocalWorkspaceBackend
        from devx.harness.sync import DualContextSyncEngine

        remote_backend = getattr(self.app_ref, "_remote_backend", None)
        if remote_backend is None:
            self.app_ref.call_from_thread(self._set_status, "Not connected to a remote workspace.")
            return

        try:
            local_backend = LocalWorkspaceBackend(getattr(self.app_ref, "_workspace", Path.cwd()))
            dual = DualWorkspaceBackend(local_backend, remote_backend)
            diffs = DualContextSyncEngine(dual).diff_all()
        except Exception as exc:
            self.app_ref.call_from_thread(self._set_status, f"Sync scan failed: {exc}")
            return

        self.app_ref.call_from_thread(self._apply_diffs, diffs)

    def _set_status(self, message: str) -> None:
        if not self.is_mounted:
            return
        self.query_one("#sync-status", Static).update(message)

    def _apply_diffs(self, diffs: list[tuple[str, str]]) -> None:
        if not self.is_mounted:
            return
        log_view = self.query_one("#diff-preview", RichLog)
        status = self.query_one("#sync-status", Static)
        log_view.clear()
        self._diff_paths = [path for path, _ in diffs]

        if not diffs:
            status.update("✅ All files are identical between local workspace and remote VPS.")
        else:
            status.update(f"Found {len(diffs)} file(s) with differences:")
            for path, diff_str in diffs:
                log_view.write(f"[bold cyan]--- {path} ---[/bold cyan]\n{diff_str}\n")

    @work(thread=True, exclusive=True, group="sync-action")
    def _sync(self, direction: str) -> None:
        from devx.harness.dual_context import DualWorkspaceBackend
        from devx.harness.local_backend import LocalWorkspaceBackend
        from devx.harness.sync import DualContextSyncEngine

        remote_backend = getattr(self.app_ref, "_remote_backend", None)
        if remote_backend is None:
            self.app_ref.call_from_thread(self._set_status, "Not connected to a remote workspace.")
            return

        try:
            local_backend = LocalWorkspaceBackend(getattr(self.app_ref, "_workspace", Path.cwd()))
            dual = DualWorkspaceBackend(local_backend, remote_backend)
            engine = DualContextSyncEngine(dual)

            paths = list(self._diff_paths)
            if not paths:
                paths = [path for path, _ in engine.diff_all()]
            if not paths:
                self.app_ref.call_from_thread(self._set_status, "Nothing to synchronize.")
                return

            results = engine.sync_batch(paths, direction=direction)  # type: ignore[arg-type]
        except Exception as exc:
            self.app_ref.call_from_thread(self._set_status, f"Synchronization failed: {exc}")
            return

        succeeded = sum(1 for ok in results.values() if ok)
        verb = "Pushed" if direction == "push" else "Pulled"
        self.app_ref.call_from_thread(
            self._finish_sync,
            f"{verb} {succeeded} of {len(results)} file(s).",
        )

    def _finish_sync(self, message: str) -> None:
        if not self.is_mounted:
            return
        self._set_status(message)
        # Re-scan so the preview reflects what is left to sync.
        self._load_diffs()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-close":
            self.dismiss()
        elif btn_id == "btn-refresh":
            self._load_diffs()
        elif btn_id == "btn-push":
            self._set_status("Pushing local changes to remote VPS...")
            self._sync("push")
        elif btn_id == "btn-pull":
            self._set_status("Pulling remote changes to local workspace...")
            self._sync("pull")


class RemoteSessionsModal(ModalScreen[None]):
    """Modal displaying sessions running on the remote VPS."""

    DEFAULT_CSS = """
    RemoteSessionsModal {
        align: center middle;
    }
    #remote-sessions-dialog {
        width: 86;
        height: 28;
        padding: 1 2;
        background: #181818;
        border: round #bdbdbd;
    }
    #sessions-list {
        height: 1fr;
        border: solid #333333;
        background: #111111;
    }
    #sessions-actions {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    """

    BINDINGS = [Binding("escape", "dismiss_modal", "Close")]

    def __init__(self, app_ref: DevTUI):
        super().__init__()
        self.app_ref = app_ref
        self.selected_session_id: str | None = None
        self._session_ids: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="remote-sessions-dialog"):
            yield Label("Remote VPS Sessions", id="dialog-title")
            yield Static("Loading remote sessions...", id="sessions-status")
            yield ListView(id="sessions-list")
            with Horizontal(id="sessions-actions"):
                yield Button("Attach", id="btn-attach")
                yield Button("Cancel Run", id="btn-cancel")
                yield Button("Refresh", id="btn-refresh")
                yield Button("Close", id="btn-close")

    def on_mount(self) -> None:
        self._load_sessions()

    def action_dismiss_modal(self) -> None:
        self.dismiss()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.item and event.item.id and event.item.id.startswith("sess-"):
            self.selected_session_id = event.item.id[len("sess-"):]

    @work(thread=True, exclusive=True, group="sessions-load")
    def _load_sessions(self) -> None:
        from devx.harness.remote_client import RemoteSessionClient

        remote_backend = getattr(self.app_ref, "_remote_backend", None)
        if remote_backend is None:
            self.app_ref.call_from_thread(self._apply_sessions, None)
            return

        try:
            sessions = RemoteSessionClient(remote_backend).list_sessions()
        except Exception as exc:
            self.app_ref.call_from_thread(self._apply_sessions, None, str(exc))
            return

        self.app_ref.call_from_thread(self._apply_sessions, sessions)

    def _apply_sessions(self, sessions: list[RemoteSessionInfo] | None, error: str | None = None) -> None:
        if not self.is_mounted:
            return
        status = self.query_one("#sessions-status", Static)
        list_view = self.query_one("#sessions-list", ListView)
        list_view.clear()
        self._session_ids = []

        if error is not None:
            status.update(f"Failed to load sessions: {error}")
            return
        if sessions is None:
            status.update("Not connected to a remote workspace.")
            return
        if not sessions:
            status.update("No active or saved sessions found on remote VPS.")
            self.selected_session_id = None
            return

        status.update(f"Found {len(sessions)} session(s) on remote host:")
        for s in sessions:
            badge = "🟢 RUNNING" if s.is_active else f"⚪ {s.status.upper()}"
            label_text = f"[{badge}] {s.session_id[:8]} • {s.task[:40]} • step {s.current_step}"
            list_view.append(ListItem(Label(label_text), id=f"sess-{s.session_id}"))
            self._session_ids.append(s.session_id)

        if self.selected_session_id not in self._session_ids:
            self.selected_session_id = self._session_ids[0]

    def _set_sessions_status(self, message: str) -> None:
        if not self.is_mounted:
            return
        self.query_one("#sessions-status", Static).update(message)

    @work(thread=True, exclusive=True, group="sessions-attach")
    def _attach_session(self, session_id: str) -> None:
        from devx.harness.remote_client import RemoteSessionClient

        remote_backend = getattr(self.app_ref, "_remote_backend", None)
        if remote_backend is None:
            self.app_ref.call_from_thread(self._set_sessions_status, "Not connected to a remote workspace.")
            return

        client = RemoteSessionClient(remote_backend)
        try:
            session = client.get_session(session_id)
            if not session:
                self.app_ref.call_from_thread(
                    self._set_sessions_status, f"Remote session not found: {session_id}"
                )
                return
            events = client.get_events(session_id)
        except Exception as exc:
            self.app_ref.call_from_thread(self._set_sessions_status, f"Could not attach: {exc}")
            return

        lines = [
            f"Attached to remote session {session_id[:8]} ({session.status}). Past events: {len(events)}"
        ]
        for ev in events[-10:]:
            lines.append(f"  [remote {ev.get('type')}]: {ev.get('data')}")
        # ``_write`` is the app's internal transcript writer; fetch it once so
        # the callback is invoked on the UI thread.
        write = getattr(self.app_ref, "_write")
        self.app_ref.call_from_thread(write, "\n".join(lines))
        self.app_ref.call_from_thread(self.dismiss)

    @work(thread=True, exclusive=True, group="sessions-cancel")
    def _cancel_session(self, session_id: str) -> None:
        from devx.harness.remote_client import RemoteSessionClient

        remote_backend = getattr(self.app_ref, "_remote_backend", None)
        if remote_backend is None:
            self.app_ref.call_from_thread(self._set_sessions_status, "Not connected to a remote workspace.")
            return

        try:
            ok = RemoteSessionClient(remote_backend).cancel_session(session_id)
        except Exception as exc:
            self.app_ref.call_from_thread(self._set_sessions_status, f"Could not cancel: {exc}")
            return

        message = (
            f"Cancelled remote session {session_id[:8]}."
            if ok
            else f"Could not cancel remote session {session_id[:8]}."
        )
        self.app_ref.call_from_thread(self._set_sessions_status, message)
        self.app_ref.call_from_thread(self._load_sessions)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-close":
            self.dismiss()
        elif btn_id == "btn-refresh":
            self._load_sessions()
        elif btn_id == "btn-attach":
            if not self.selected_session_id:
                self._set_sessions_status("Select a session to attach.")
            else:
                self._set_sessions_status(f"Attaching to {self.selected_session_id[:8]}...")
                self._attach_session(self.selected_session_id)
        elif btn_id == "btn-cancel":
            if not self.selected_session_id:
                self._set_sessions_status("Select a session to cancel.")
            else:
                self._set_sessions_status(f"Cancelling {self.selected_session_id[:8]}...")
                self._cancel_session(self.selected_session_id)
