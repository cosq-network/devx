from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from textual.app import App, ComposeResult
    from textual.containers import Horizontal, Vertical
    from textual.widgets import Header, Input, ProgressBar, RichLog, Static
else:
    try:
        from textual.app import App, ComposeResult
        from textual.containers import Horizontal, Vertical
        from textual.widgets import Header, Input, ProgressBar, RichLog, Static
    except ImportError:  # pragma: no cover
        class App:
            pass
        
        class ComposeResult:
            pass
        
        class Horizontal:
            pass
        
        class Vertical:
            pass
        
        class Header:
            pass
        
        class Input:
            pass
        
        class ProgressBar:
            pass
        
        class RichLog:
            pass
        
        class Static:
            pass

if TYPE_CHECKING:
    from devx.harness.backend import WorkspaceBackend
    from devx.harness.runtime import CancellationToken

from devx.tui.components import (
    ProviderSetupModal,
    HelpSystem,
    ProviderManager,
    ModelManager,
    SessionManager,
    ActionHandlers,
    AgentRunner,
    PromptInput,
)


class DevTUI(App):
    CSS_PATH = None
    TITLE = "devx • coding agent"
    SUB_TITLE = "local-first • approval-gated"
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("f1", "show_help", "Help"),
        ("ctrl+l", "clear_chat", "Clear"),
        ("ctrl+shift+c", "copy_transcript", "Copy transcript"),
        ("ctrl+insert", "copy_transcript", "Copy transcript"),
        ("f2", "copy_transcript", "Copy transcript"),
        ("f3", "copy_latest_response", "Copy response"),
        ("ctrl+c", "copy_or_cancel", "Cancel"),
        ("ctrl+q", "quit", "Quit"),
        ("escape", "cancel", "Cancel run"),
        ("ctrl+p", "open_provider_selector", "Provider"),
        ("ctrl+s", "open_ssh_manager", "SSH"),
    ]
    DOUBLE_CTRL_C_WINDOW: ClassVar[float] = 1.5
    CSS = """
    $primary: #303030;
    $secondary: #4a4a4a;
    $accent: #bdbdbd;
    $success: #d0d0d0;
    $warning: #b0b0b0;
    $error: #bdbdbd;
    $surface: #111111;
    $panel: #1c1c1c;
    $text: #f2f2f2;
    $text-muted: #999999;
    $surface-lighten-1: #1b1b1b;
    $surface-lighten-2: #242424;

    Screen {
        background: #111111;
        width: 100%;
        height: 100%;
    }
    Screen > Vertical {
        width: 100%;
        height: 100%;
    }
    Header {
        background: #202020;
        color: #f2f2f2;
    }
    /* Modal popups: a centred panel over a dimmed backdrop. */
    ApprovalModal,
    SecretInputModal,
    PlanPreviewModal,
    ProviderSetupModal,
    ProviderSelectionModal {
        align: center middle;
        background: #000000a0;
    }
    #approval-dialog,
    #secret-dialog,
    #plan-preview-dialog,
    #provider-selector,
    #quit-dialog {
        width: 72;
        max-width: 90%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        background: #151515;
        border: round $accent;
        color: $text;
    }
    #approval-dialog {
        width: 78;
    }
    #quit-dialog {
        width: 54;
    }
    #approval-dialog > Label:first-child,
    #plan-preview-dialog > Label:first-child,
    #provider-selector #dialog-title {
        text-style: bold;
        color: $text;
        margin-bottom: 1;
    }
    #approval-reason-label {
        color: $text-muted;
    }
    #approval-preview,
    #approval-details,
    #secret-dialog > Label:first-child {
        color: $text-muted;
        margin-bottom: 1;
    }
    #plan-content {
        height: auto;
        max-height: 24;
        overflow-y: auto;
        padding: 1;
        background: #0d0d0d;
        border: round #303030;
        color: $text-muted;
        margin-bottom: 1;
    }
    .dialog-actions {
        height: auto;
        margin-top: 1;
        align-horizontal: center;
    }
    .dialog-actions Button {
        margin: 0 1;
        min-width: 14;
        height: 3;
        padding: 0 2;
    }
    ProviderSelectionModal {
        align: center middle;
    }
    #welcome {
        height: auto;
        width: 100%;
        margin: 0;
        padding: 1 2 0 2;
        background: #111111;
    }
    #welcome-title {
        color: #e0e0e0;
        text-style: bold;
    }
    #welcome-subtitle {
        color: #999999;
        padding: 0 0 1 0;
    }
    #chat-view {
        height: 1fr;
        width: 100%;
        border: none;
        padding: 1 2;
        margin: 0;
        background: #111111;
        scrollbar-size: 1 1;
    }
    #input-bar {
        height: 3;
        width: 100%;
        margin: 0;
        padding: 1 2;
        border: none;
        background: #1b1b1b;
    }
    #workspace-banner {
        height: 1;
        width: 100%;
        padding: 0 2;
        background: #171717;
        color: #d0d0d0;
        content-align: left middle;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    #status-bar {
        height: 1;
        width: 100%;
        margin: 0;
        padding: 0 1;
        background: #1c1c1c;
        color: #d0d0d0;
    }
    #status-bar .status-item {
        width: 1fr;
        content-align: left middle;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    #status-text {
        color: #d0d0d0;
    }
    #model-text {
        color: #bdbdbd;
    }
    #workspace-text {
        width: 2fr;
        color: #bdbdbd;
    }
    #session-text {
        width: 1fr;
    }
    #progress-bar {
        width: 4;
        height: 1;
        padding: 0 1 0 0;
        background: $panel;
        color: $accent;
        text-style: bold;
        display: none;
    }
    #input-bar:focus {
        border: none;
        background: #242424;
    }
    Button {
        background: #303030;
        color: #f2f2f2;
        border: none;
    }
    Button:hover, Button:focus {
        background: #4a4a4a;
        color: #ffffff;
    }
    #setup-dialog {
        width: 72;
        max-width: 90%;
        height: auto;
        padding: 1 2;
        background: #151515;
        border: round #bdbdbd;
    }
    #setup-title {
        color: #e0e0e0;
        text-style: bold;
    }
    #setup-help, #setup-error, #setup-provider-hint {
        color: #999999;
        margin-bottom: 1;
    }
    #setup-error {
        color: #bdbdbd;
    }
    #setup-actions {
        width: 100%;
        height: auto;
        align: center middle;
    }
    #setup-actions Button {
        margin: 1 1;
        padding: 1 2;
    }
    #setup-save {
        background: #3a3a3a;
        color: #ffffff;
    }
    #setup-exit {
        background: #252525;
        color: #d0d0d0;
    }
    """

    def __init__(self, session_id: str | None = None):
        super().__init__()
        self.session_id = session_id or "default"
        self._remote_ssh = ""
        self._remote_backend: WorkspaceBackend | None = None
        try:
            from devx.config import Settings
            _loaded = Settings.load()
            self._workspace = _loaded.workspace
            self._remote_ssh = _loaded.remote_ssh or ""
            self._mode = _loaded.mode
        except (OSError, ValueError):
            self._workspace = Path.cwd()
            self._mode = "code"
        self._cancellation: CancellationToken | None = None
        self._requested_agent = "supervisor"
        self._transcript: list[str] = []
        self._latest_response = ""
        self._run_active = False
        self._ctrl_c_armed = False
        self._ctrl_c_at = 0.0
        self._approval_waiters: set[object] = set()
        self._approval_waiters_lock = threading.Lock()

        # Initialize component managers
        self.help = HelpSystem(self)
        self.providers = ProviderManager(self)
        self.models = ModelManager(self)
        self.sessions = SessionManager(self)
        self.actions = ActionHandlers(self)
        self.runner = AgentRunner(self)

    def _quit_now(self) -> None:
        with self._approval_waiters_lock:
            waiters = tuple(self._approval_waiters)
            self._approval_waiters.clear()
        for waiter in waiters:
            try:
                waiter.set()  # type: ignore[union-attr]
            except Exception:
                pass
        if getattr(self, "_remote_backend", None) is not None:
            try:
                self._remote_backend.close()
            except Exception:
                pass
            self._remote_backend = None
        self.exit()

    def request_quit_confirmation(self) -> None:
        from devx.tui.components.modals import QuitConfirmationModal

        def finish(confirmed: bool) -> None:
            if confirmed:
                self._quit_now()

        self.push_screen(QuitConfirmationModal(finish))

    def action_quit(self) -> None:
        """Request confirmation before quitting from a keyboard binding/modal."""
        self.request_quit_confirmation()

    def action_cancel(self) -> None:
        diagnostic_cancel = getattr(self, "_infra_diagnose_cancellation", None)
        if diagnostic_cancel is not None:
            diagnostic_cancel.cancel()
        self.actions.cancel_run()

    def action_open_ssh_manager(self) -> None:
        from devx.tui.components.ssh_modal import SSHConnectionManagerModal
        self.push_screen(SSHConnectionManagerModal(self))

    def _call_on_ui_thread(self, callback, *args, **kwargs):
        """Run a UI mutation on Textual's app thread when called remotely."""
        call_from_thread = getattr(self, "call_from_thread", None)
        if callable(call_from_thread):
            try:
                return call_from_thread(callback, *args, **kwargs)
            except RuntimeError:
                # Already on the app thread (or running under a lightweight test double).
                pass
        return callback(*args, **kwargs)

    @property
    def _model_choices(self) -> list[str]:
        return self.models._model_choices

    @property
    def _provider_choices(self) -> list[str]:
        return self.providers._provider_choices

    @property
    def chat_text(self) -> str:
        """Return the current chat content as text (for test compatibility)."""
        return "\n".join(self._transcript)

    def compose(self) -> ComposeResult:
        from devx.completion.suggester import CommandMentionSuggester

        with Vertical():
            yield Header(show_clock=True)
            with Vertical(id="welcome"):
                yield Static("DEVX CODING AGENT", id="welcome-title")
                yield Static(
                    "Describe a task, reference files with @path, or use /help for commands.",
                    id="welcome-subtitle",
                )
            yield RichLog(
                id="chat-view",
                wrap=True,
                highlight=True,
                auto_scroll=True,
                markup=True,
            )
            yield Static(f"cwd: {self._workspace_display()}", id="workspace-banner")
            yield PromptInput(
                placeholder="Enter a task... use /commands or @file mentions",
                suggester=CommandMentionSuggester(self._workspace),
                id="input-bar",
            )
            with Horizontal(id="status-bar"):
                yield ProgressBar(id="progress-bar", total=None, show_bar=True, show_percentage=False, show_eta=False)
                yield Static("● ready", id="status-text", classes="status-item")
                yield Static("", id="notice-text", classes="status-item")
                yield Static("openai:gpt-4o", id="model-text", classes="status-item")
                yield Static(f"dir: {self._workspace_display()}", id="workspace-text", classes="status-item")
                yield Static(f"session: {self.session_id}", id="session-text", classes="status-item")

    def _workspace_display(self) -> str:
        """Return the active local or remote workspace for the status bar."""
        remote = getattr(self, "_remote_ssh", "")
        local_dir = str(getattr(self, "_workspace", Path.cwd()))
        if remote and getattr(self, "_remote_backend", None) is not None:
            return f"{local_dir} ⇄ {remote}"
        return local_dir

    def update_workspace_status(self) -> None:
        try:
            workspace = self.query_one("#workspace-text", Static)
            workspace.update(f"dir: {self._workspace_display()}")
        except Exception:
            pass
        try:
            banner = self.query_one("#workspace-banner", Static)
            banner.update(f"cwd: {self._workspace_display()}")
        except Exception:
            pass

    def update_model_status(self) -> None:
        try:
            from devx.config import Settings

            try:
                settings = Settings.load(workspace=getattr(self, "_workspace", None))
            except TypeError:
                settings = Settings.load()
            model_widget = self.query_one("#model-text", Static)
            model_widget.update(f"{settings.provider}:{settings.model}")
        except Exception:
            pass

    def on_mount(self) -> None:
        from devx.config import Settings

        self.update_model_status()
        settings = Settings.load()
        if self._needs_provider_setup(settings):
            self.push_screen(ProviderSetupModal(settings, self._finish_setup))
        else:
            self._finish_setup()

    @staticmethod
    def _needs_provider_setup(settings) -> bool:
        return settings.provider != "ollama" and settings.api_key in {"", "sk-placeholder"}

    def _finish_setup(self) -> None:
        self.update_workspace_status()
        self.update_model_status()
        self.query_one("#input-bar", Input).focus()
        self._write("Ready. Type a task or /help for commands.")

    def _finish_reconfiguration(self) -> None:
        from devx.config import Settings

        settings = Settings.load()
        self._workspace = settings.workspace
        self.update_workspace_status()
        self.update_model_status()
        self._write(f"Configuration saved: {settings.provider} / {settings.model}")
        self.query_one("#input-bar", Input).focus()

    def _set_running(self, active: bool) -> None:
        progress = self.query_one("#progress-bar", ProgressBar)
        status = self.query_one("#status-text", Static)
        if active:
            progress.display = True
            progress.progress = 0
            status.update("◌ thinking...")
            self._progress_value = 0
            self._progress_direction = 1
            if not hasattr(self, "_progress_interval") or not self._progress_interval:
                self._progress_interval = self.set_interval(0.25, self._tick_progress)
        else:
            progress.display = False
            progress.progress = 0
            status.update("● ready")
            if hasattr(self, "_progress_interval") and self._progress_interval:
                self._progress_interval.stop()
                self._progress_interval = None

    def _notify(self, message: str) -> None:
        """Show a short-lived clipboard/export notification independently of run state."""
        try:
            notice = self.query_one("#notice-text", Static)
            notice.update(message)
            timer = getattr(self, "set_timer", None)
            if callable(timer):
                timer(4.0, lambda: notice.update(""))
        except Exception:
            # Keeps actions usable before compose/mount and with small test doubles.
            try:
                self.query_one("#status-text", Static).update(message)
            except Exception:
                pass

    def _tick_progress(self) -> None:
        try:
            progress = self.query_one("#progress-bar", ProgressBar)
            self._progress_value = max(0, min(100, self._progress_value + self._progress_direction * 8))
            if self._progress_value >= 100:
                self._progress_direction = -1
            elif self._progress_value <= 0:
                self._progress_direction = 1
            progress.progress = self._progress_value
        except Exception:
            pass

    def action_show_help(self, topic: str = "") -> None:
        self.help.show_help(topic)

    def action_open_provider_selector(self) -> None:
        """Open the provider and model selection popup widget."""
        self.providers.open_selector()

    def _on_provider_selection_confirmed(self, provider: str, model: str) -> None:
        """Handle confirmed provider/model selection from the modal.

        The modal persists the choice through ``apply_init``; this only keeps
        the status bar in sync.
        """
        self.update_model_status()

    def action_clear_chat(self) -> None:
        self.actions.clear_chat()

    def action_copy_transcript(self) -> None:
        self.actions.copy_transcript()

    def action_copy_latest_response(self) -> None:
        self.actions.copy_latest_response()

    def action_copy_or_cancel(self) -> None:
        self.actions.copy_or_cancel()

    def _write(self, message: str) -> None:
        self._transcript.append(message)
        try:
            chat = self.query_one("#chat-view", RichLog)
            chat.write(message)
        except Exception:
            # Fallback for when RichLog is not available
            pass

    def _start_infra_diagnose(self, include_configs: bool = False) -> None:
        """Run the shared remote diagnostic service with per-operation approvals."""
        backend = self._remote_backend
        if backend is None:
            self._write("Connect an SSH workspace first with /remote connect <target>.")
            return
        self._write("Starting remote diagnosis. Each requested host operation needs separate approval.")
        from devx.harness.runtime import CancellationToken
        cancellation = CancellationToken()
        self._infra_diagnose_cancellation = cancellation

        def worker() -> None:
            from devx.harness.approval import ApprovalDecision, ApprovalRequest
            from devx.harness.remote_diagnostics import run_remote_diagnostics
            from devx.harness.runtime import RunCancelled
            from devx.tui.components.modals import ApprovalModal

            def approve(reason: str, target: str) -> bool:
                cancellation.raise_if_cancelled()
                event = threading.Event()
                decision = {"value": ApprovalDecision.DENY}
                pending_modal = {"value": None}
                request = ApprovalRequest("infra-diagnose", "remote read", target, reason)
                def finish(value) -> None:
                    decision["value"] = value
                    if value == ApprovalDecision.CANCEL:
                        cancellation.cancel()
                    event.set()
                def show() -> None:
                    modal = ApprovalModal(request, finish)
                    pending_modal["value"] = modal
                    self.push_screen(modal)
                self._call_on_ui_thread(show)
                while not event.wait(0.2):
                    if cancellation.cancelled or not getattr(self, "is_running", True):
                        cancellation.cancel()
                        modal = pending_modal["value"]
                        if modal is not None and getattr(self, "is_running", True):
                            self._call_on_ui_thread(modal.dismiss)
                        return False
                if decision["value"] == ApprovalDecision.CANCEL:
                    raise RunCancelled("Remote diagnosis cancelled")
                return decision["value"] == ApprovalDecision.APPROVE

            try:
                findings = run_remote_diagnostics(
                    backend, approve, include_configs=include_configs, cancellation=cancellation,
                )
                for item in findings:
                    self._call_on_ui_thread(self._write, f"[{item['status']}] {item['check']}: {item['evidence']}")
            except Exception as exc:
                self._call_on_ui_thread(self._write, f"Remote diagnosis stopped: {exc}")
            finally:
                if getattr(self, "_infra_diagnose_cancellation", None) is cancellation:
                    self._infra_diagnose_cancellation = None
        threading.Thread(target=worker, name="devx-infra-diagnose", daemon=True).start()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        value = event.value.strip()
        event.input.value = ""
        if not value:
            return
        if value == "/paste":
            self.actions.paste_clipboard()
        elif value == "/export" or value.startswith("/export "):
            self.actions.export_transcript(value.partition(" ")[2])
        elif value == "/copy last":
            self.action_copy_latest_response()
        elif value == "/exit":
            self.request_quit_confirmation()
        elif value in {"/setup", "/configure"}:
            self.actions.open_setup()
        elif value == "/clear":
            self.action_clear_chat()
        elif value == "/help":
            self.action_show_help()
        elif value.startswith("/help "):
            self.action_show_help(value.partition(" ")[2])
        elif value == "/copy":
            self.action_copy_transcript()
        elif value == "/diff":
            self.actions.show_diff()
        elif value in {"/undo", "/rollback"}:
            self.actions.undo_last_run()
        elif value.startswith("/plan "):
            task = value.partition(" ")[2].strip()
            self.actions.run_plan(task)
        elif value == "/provider" or value == "/provider list":
            self.providers.show_providers()
        elif value == "/provider select":
            self.providers.open_selector()
        elif value.startswith("/provider use "):
            self.providers.select_provider(value.partition(" ")[2].partition(" ")[2])
        elif value.startswith("/provider "):
            self.providers.select_provider(value.partition(" ")[2])
        elif value == "/model" or value in {"/model catalog", "/model list"}:
            self.models.show_catalog()
        elif value.startswith("/model catalog "):
            self.models.show_catalog(value.partition(" ")[2].partition(" ")[2])
        elif value == "/model live":
            self.models.show_models()
        elif value.startswith("/model live "):
            self.models.show_models(value.partition(" ")[2].partition(" ")[2])
        elif value.startswith("/model use "):
            self.models.select_model(value.partition(" ")[2].partition(" ")[2])
        elif value.startswith("/model "):
            model_value = value.partition(" ")[2]
            if model_value.isdigit():
                self.models.select_model(model_value)
            else:
                self.models.show_models(model_value)
        elif value == "/login" or value.startswith("/login "):
            provider = value.partition(" ")[2].strip() or "openrouter"
            self.actions.login_provider(provider)
        elif value == "/auth" or value == "/auth status":
            self.actions.auth_status()
        elif value == "/auth login" or value.startswith("/auth login "):
            provider = value.partition(" ")[2].partition(" ")[2].strip() or "openrouter"
            self.actions.login_provider(provider)
        elif value == "/auth logout" or value.startswith("/auth logout "):
            provider = value.partition(" ")[2].partition(" ")[2].strip() or "openrouter"
            self.actions.auth_logout(provider)
        elif value == "/api-key set":
            self.actions.set_api_key()
        elif value == "/config show":
            self.actions.show_config()
        elif value == "/config reload":
            self.actions.reload_config()
        elif value in {"/config reset", "/config clear"}:
            self.actions.reset_config()
        elif value == "/session":
            self.sessions.list_sessions()
        elif value in {"/tree", "/session tree"}:
            self.sessions.show_tree()
        elif value in {"/compact", "/session compact"}:
            self.sessions.compact_session()
        elif value == "/fork" or value.startswith("/fork "):
            fork_name = value.partition(" ")[2].strip() if value.startswith("/fork ") else ""
            self.sessions.fork_session(fork_name)
        elif value == "/mode" or value.startswith("/mode "):
            mode_name = value.partition(" ")[2].strip() if value.startswith("/mode ") else ""
            self.actions.set_mode(mode_name)
        elif value.startswith("/session use "):
            self.sessions.switch_session(value.partition(" ")[2].partition(" ")[2])
        elif (value.startswith("/session ") and not value.startswith("/session rename ")
              and not value.startswith("/session export ") and not value.startswith("/session import ")
              and not value.startswith("/session tree") and not value.startswith("/session compact")):
            self.sessions.switch_session(value.partition(" ")[2].strip())
        elif value.startswith("/agent"):
            requested = value.partition(" ")[2].strip() or "supervisor"
            self.actions.set_agent(requested)
        elif value == "/cancel":
            diagnostic_cancel = getattr(self, "_infra_diagnose_cancellation", None)
            if diagnostic_cancel is not None:
                diagnostic_cancel.cancel()
            self.actions.cancel_run()
        elif value.startswith("/session rename "):
            name = value.partition(" ")[2].partition(" ")[2].strip()
            self.sessions.rename_session(name)
        elif value.startswith("/session export "):
            destination = value.partition(" ")[2].partition(" ")[2].strip()
            self.sessions.export_session(destination)
        elif value.startswith("/session import "):
            source = value.partition(" ")[2].partition(" ")[2].strip()
            self.sessions.import_session(source)
        elif value.startswith("/remote connect ") or value.startswith("/remote use "):
            uri = value.partition(" ")[2].partition(" ")[2].strip()
            self.actions.connect_remote(uri)
        elif value in {"/remote disconnect", "/remote reset"}:
            self.actions.disconnect_remote()
        elif value == "/remote sessions":
            self.actions.list_remote_sessions()
        elif value.startswith("/remote attach "):
            self.actions.attach_remote_session(value.partition(" ")[2].strip())
        elif value.startswith("/remote launch "):
            self.actions.launch_remote_session(value.partition(" ")[2].strip())
        elif value == "/remote":
            self._write("Usage: /remote connect <ssh-uri-or-name>, /remote disconnect, /remote sessions, /remote attach <id>, /remote launch <prompt>")
        elif value == "/infra-diagnose" or value.startswith("/infra-diagnose "):
            self._start_infra_diagnose("--include-configs" in value.split())
        elif value in {"/ssh", "/connections"}:
            self.action_open_ssh_manager()
        elif value == "/sync" or value.startswith("/sync "):
            self.actions.sync_files(value.partition(" ")[2].strip())
        elif value == "/review" or value.startswith("/review "):
            focus = value.partition(" ")[2].strip() if value.startswith("/review ") else "all"
            self.actions.run_review(focus=focus)
        elif value == "/design" or value.startswith("/design "):
            kind = value.partition(" ")[2].strip() if value.startswith("/design ") else "flowchart"
            self.actions.run_design(kind=kind)
        elif value.startswith("/adr "):
            adr_title = value.partition(" ")[2].strip()
            self.actions.create_adr(adr_title)
        elif value == "/test" or value.startswith("/test "):
            sub = value.partition(" ")[2].strip() if value.startswith("/test ") else "impact"
            parts = sub.split(maxsplit=1)
            action = parts[0] if parts else "impact"
            target = parts[1] if len(parts) > 1 else ""
            self.actions.run_test(action=action, target=target)
        elif value.startswith("/"):
            self._write(f"Unknown command: {value.split(maxsplit=1)[0]}. Type /help for commands.")
        else:
            if self._run_active:
                self._write("A run is already active. Use /cancel before starting another task.")
                return
            self._write(f"> {value}")
            self._run_active = True
            self._set_running(True)
            self.run_worker(self.runner.ask(value, plan_first=True), exclusive=False)


if App is not object:
    DevxTUI = DevTUI  # type: ignore[assignment]
else:
    class DevxTUI:  # pragma: no cover
        def __init__(self, session_id=None): self.session_id = session_id
        def run(self): raise RuntimeError("Install the TUI extra: pip install 'devx-coding-agent[tui]'")
