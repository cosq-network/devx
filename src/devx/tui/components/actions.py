from __future__ import annotations

import sqlite3
import time
from typing import TYPE_CHECKING

try:
    from textual.widgets import RichLog, Static
except ImportError:
    class RichLog:
        pass
    class Static:
        pass

if TYPE_CHECKING:
    from devx.tui.app import DevTUI


class ActionHandlers:
    def __init__(self, app: DevTUI):
        self.app = app

    def show_diff(self) -> None:
        from devx.config import Settings
        from devx.harness.permissions import PermissionPolicy
        from devx.harness.tools import WorkspaceTools

        settings = Settings.load()
        if getattr(self.app, "_remote_ssh", ""):
            object.__setattr__(settings, "remote_ssh", self.app._remote_ssh)
        backend = getattr(self.app, "_remote_backend", None)
        result = WorkspaceTools(
            PermissionPolicy.from_settings(settings),
            max_bytes=settings.max_file_bytes,
            timeout=settings.command_timeout,
            backend=backend,
        ).git_diff()
        self.app._write(result.output or "No uncommitted changes.")

    def undo_last_run(self) -> None:
        from devx.config import Settings
        from devx.harness.changes import ChangeJournal
        from devx.harness.session import SessionStore

        settings = Settings.load()
        try:
            session = SessionStore(settings.session_db).load(self.app.session_id)
        except (OSError, sqlite3.Error) as exc:
            self.app._write(f"Unable to load session: {exc}")
            return
        run_id = (session or {}).get("metadata", {}).get("last_run_id")
        if not run_id:
            self.app._write("No completed run is available to undo.")
            return
        try:
            backend = getattr(self.app, "_remote_backend", None)
            restored = ChangeJournal(settings.session_db).rollback(run_id, backend=backend)
        except (OSError, sqlite3.Error) as exc:
            self.app._write(f"Unable to undo changes: {exc}")
            return
        self.app._write("Restored: " + ", ".join(restored) if restored else "No safe changes to restore.")

    def cancel_run(self) -> str:
        """Request cancellation of the active run; returns the chat message."""
        if self.app._cancellation:
            self.app._cancellation.cancel()
            message = "Cancellation requested."
            self.app._write(message)
        else:
            message = "No active run."
            self.app._write(message)
        self._notify(message)
        return message

    def clear_chat(self) -> None:
        chat = self.app.query_one("#chat-view", RichLog)
        chat.clear()
        self.app._transcript.clear()
        self.app._latest_response = ""
        self.app._write("Chat cleared. Ready for your next task.")

    def copy_transcript(self) -> str:
        from devx.tui.components.modals import copy_to_clipboard
        # RichLog doesn't have selected_text, use transcript
        content = "\n".join(self.app._transcript)
        try:
            label = copy_to_clipboard(content, app=self.app)
        except RuntimeError as exc:
            message = f"● copy failed: {exc}"
        else:
            label = label or ""
            suffix = f" ({label})" if label else ""
            lines = len(content.splitlines())
            message = f"● copied full transcript ({lines} lines){suffix}"
        self._notify(message)
        return message

    def copy_latest_response(self) -> str:
        from devx.tui.components.modals import copy_to_clipboard

        content = getattr(self.app, "_latest_response", "")
        if not content:
            message = "● response copy failed: no latest response is available."
            self._notify(message)
            return message
        try:
            label = copy_to_clipboard(content, app=self.app)
        except RuntimeError as exc:
            message = f"● response copy failed: {exc}"
        else:
            lines = len(content.splitlines())
            suffix = f" ({label})" if label else ""
            message = f"● copied latest response ({lines} lines){suffix}"
        self._notify(message)
        return message

    def copy_or_cancel(self) -> None:
        """Cancel on first Ctrl+C; double Ctrl+C requests a confirmed quit."""
        now = time.monotonic()
        window = float(getattr(self.app, "DOUBLE_CTRL_C_WINDOW", 1.5))
        if getattr(self.app, "_ctrl_c_armed", False) and (
            now - getattr(self.app, "_ctrl_c_at", 0.0)
        ) <= window:
            self.app._ctrl_c_armed = False
            request_quit = getattr(self.app, "request_quit_confirmation", None)
            if callable(request_quit):
                request_quit()
            else:
                action_quit = getattr(self.app, "action_quit", None)
                if callable(action_quit):
                    action_quit()
                else:
                    self._notify("● quit confirmation unavailable — press Ctrl+C again to quit")
            return
        self.app._ctrl_c_at = now
        self.app._ctrl_c_armed = True
        self.cancel_run()
        self._schedule_disarm(window)

    def _schedule_disarm(self, window: float) -> None:
        try:
            set_timer = getattr(self.app, "set_timer", None)
            if callable(set_timer):
                set_timer(window, self._disarm_ctrl_c)
        except Exception:
            pass

    def _disarm_ctrl_c(self) -> None:
        self.app._ctrl_c_armed = False

    def paste_clipboard(self) -> str:
        from devx.util.clipboard import read_from_clipboard

        try:
            content = read_from_clipboard().rstrip("\n\r")
        except RuntimeError as exc:
            message = f"● paste failed: {exc}"
            self._notify(message)
            return message
        if not content:
            message = "● paste failed: clipboard is empty."
            self._notify(message)
            return message
        try:
            input_widget = self.app.query_one("#input-bar")
            input_widget.value = content
        except Exception as exc:
            message = f"● paste failed: {exc}"
        else:
            message = f"● pasted clipboard ({len(content)} characters)"
        self._notify(message)
        return message

    def export_transcript(self, destination: str) -> str:
        from pathlib import Path

        destination = destination.strip()
        if not destination:
            message = "● export failed: provide a path, for example /export notes.md"
            self._notify(message)
            self.app._write(message)
            return message
        try:
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            metadata = (
                f"# devx transcript\n\n"
                f"- Workspace: {getattr(self.app, '_workspace', '')}\n"
                f"- Session: {getattr(self.app, 'session_id', '')}\n\n"
            )
            path.write_text(metadata + "\n\n".join(self.app._transcript) + "\n", encoding="utf-8")
        except (OSError, ValueError) as exc:
            message = f"● export failed: {exc}"
        else:
            message = f"● exported transcript to {path}"
        self._notify(message)
        self.app._write(message)
        return message

    def _set_status(self, message: str) -> None:
        try:
            self.app.query_one("#status-text", Static).update(message)
        except Exception:
            pass

    def _notify(self, message: str) -> None:
        notify = getattr(self.app, "_notify", None)
        if callable(notify):
            notify(message)
            return
        # Lightweight test doubles and pre-mount callers may not expose the
        # notification widget yet.
        self._set_status(message)

    def open_setup(self) -> None:
        from devx.config import Settings
        from devx.tui.components.modals import ProviderSetupModal
        self.app.push_screen(
            ProviderSetupModal(Settings.load(), self.app._finish_reconfiguration, first_time=False)
        )

    def show_config(self) -> None:
        from devx.config import Settings
        from devx.configuration import mask_secret
        settings = Settings.load()
        self.app._write(
            f"provider: {settings.provider}\nbase_url: {settings.base_url}\nmodel: {settings.model}\napi_key: {mask_secret(settings.api_key)}\nworkspace: {settings.workspace}"
        )

    def reload_config(self) -> None:
        from devx.config import Settings
        try:
            settings = Settings.load(workspace=getattr(self.app, "_workspace", None))
        except TypeError:
            settings = Settings.load()
        self.app._workspace = settings.workspace
        update_workspace = getattr(self.app, "update_workspace_status", None)
        if callable(update_workspace):
            update_workspace()
        self.app.update_model_status()
        self.app._write(f"Configuration reloaded for future runs: {settings.provider} / {settings.model}")

    def reset_config(self) -> None:
        import os
        from pathlib import Path
        from devx.config import Settings
        from devx.configuration import UserConfig

        # 1. Reset user configuration ~/.devx/config.env
        UserConfig().reset()

        # 2. Reset legacy user configuration ~/.dev/config.env if present
        legacy_path = Path.home() / ".dev" / "config.env"
        if legacy_path.is_file():
            UserConfig(legacy_path).reset()

        # 3. Reset workspace .env if present
        workspace = getattr(self.app, "_workspace", Path.cwd())
        workspace_env = workspace / ".env"
        if workspace_env.is_file():
            UserConfig(workspace_env).reset()

        # 4. Remove process-level overrides
        for key in (
            "DEVX_PROVIDER", "DEV_PROVIDER",
            "DEVX_MODEL", "DEV_MODEL",
            "DEVX_BASE_URL", "DEV_BASE_URL",
            "DEVX_API_KEY", "DEV_API_KEY",
        ):
            os.environ.pop(key, None)

        # 5. Reload settings and update status bar
        try:
            settings = Settings.load(workspace=workspace)
        except TypeError:
            settings = Settings.load()
        self.app._workspace = settings.workspace
        update_workspace = getattr(self.app, "update_workspace_status", None)
        if callable(update_workspace):
            update_workspace()
        self.app.update_model_status()
        self.app._write(
            f"Configuration reset to defaults: {settings.provider} / {settings.model}\n"
            "Use /setup or /provider to configure your provider and model."
        )

    def set_api_key(self) -> None:
        from devx.configuration import ConfigurationError, UserConfig
        from devx.tui.components.modals import SecretInputModal

        def save_key(api_key: str) -> None:
            try:
                UserConfig().set_api_key(api_key)
                self.app._write("API key saved securely to the user configuration file.")
            except ConfigurationError as exc:
                self.app._write(str(exc))
        self.app.push_screen(SecretInputModal(save_key))

    def login_provider(self, provider: str = "openrouter") -> None:
        """Run provider OAuth sign-in (currently OpenRouter PKCE)."""
        import threading
        from devx.auth.openrouter import OpenRouterOAuthError, login_openrouter
        from devx.configuration import ConfigurationError, UserConfig, mask_secret

        name = (provider or "openrouter").strip().lower()
        if name != "openrouter":
            self.app._write("Only 'openrouter' OAuth login is supported right now. Use /api-key set for other providers.")
            return

        self.app._write("Starting OpenRouter sign-in... a browser window should open.")
        self.app._write("If the browser does not open, use CLI: devx auth login openrouter --no-browser")

        def worker() -> None:
            try:
                result = login_openrouter(
                    open_browser=True,
                    timeout=300.0,
                    notify=lambda url: self.app.call_from_thread(
                        self.app._write, f"OpenRouter sign-in URL: {url}"
                    ),
                )
                UserConfig().set_provider("openrouter")
                UserConfig().set_api_key(result.api_key)
                self.app.call_from_thread(
                    self.app._write,
                    f"OpenRouter sign-in complete. API key saved ({mask_secret(result.api_key)}). Provider set to openrouter.",
                )
                self.app.call_from_thread(self.app.update_model_status)
            except (OpenRouterOAuthError, ConfigurationError, Exception) as exc:
                self.app.call_from_thread(self.app._write, f"OpenRouter sign-in failed: {exc}")

        threading.Thread(target=worker, daemon=True, name="devx-openrouter-oauth").start()

    def auth_status(self) -> None:
        from devx.config import Settings
        from devx.configuration import mask_secret

        settings = Settings.load()
        provider = (settings.provider or "").lower().strip()
        key_configured = bool(settings.api_key and settings.api_key != "sk-placeholder")
        self.app._write(f"Active provider: {provider or '<none>'}")
        self.app._write(f"Active model: {settings.model}")
        self.app._write(f"API key: {mask_secret(settings.api_key)}")
        if provider == "openrouter":
            self.app._write(f"OpenRouter OAuth: {'configured' if key_configured else 'not configured'}")
        else:
            self.app._write("OpenRouter OAuth: not active (use /auth login openrouter)")

    def auth_logout(self, provider: str = "openrouter") -> None:
        from devx.config import Settings
        from devx.configuration import UserConfig

        name = (provider or "openrouter").strip().lower()
        if name != "openrouter":
            self.app._write("Only 'openrouter' logout is supported right now.")
            return
        settings = Settings.load()
        if settings.provider.lower().strip() != "openrouter":
            self.app._write("Active provider is not openrouter; no OpenRouter credentials removed.")
            return
        if not settings.api_key or settings.api_key == "sk-placeholder":
            self.app._write("No OpenRouter API key configured.")
            return
        UserConfig().reset(("DEVX_API_KEY", "DEV_API_KEY"))
        self.app._write("Removed OpenRouter API key from user config.")
        self.app.update_model_status()

    def set_agent(self, requested: str) -> None:
        requested = requested.strip() or "supervisor"
        if requested not in {"supervisor", "planner", "coder", "tester"}:
            self.app._write("Choose: supervisor, planner, coder, or tester")
        else:
            self.app._requested_agent = requested
            self.app.query_one("#status-text", Static).update(f"● agent: {requested}")

    def set_mode(self, requested: str) -> None:
        from devx.configuration import UserConfig
        requested = requested.strip().lower()
        valid_modes = {"architect", "code", "review", "ask"}
        if not requested:
            current = getattr(self.app, "_mode", "code")
            self.app._write(f"Current operational mode: {current}. Available: {', '.join(sorted(valid_modes))}")
            return
        if requested not in valid_modes:
            self.app._write(f"Invalid mode: {requested}. Choose one of: {', '.join(sorted(valid_modes))}")
            return
        try:
            UserConfig().set_mode(requested)
        except Exception as exc:
            self.app._write(f"Unable to save mode: {exc}")
            return
        self.app._mode = requested
        self.app.query_one("#status-text", Static).update(f"● mode: {requested}")
        self.app._write(f"Switched operational mode to: {requested}")

    def run_plan(self, task: str) -> None:
        if not task:
            self.app._write("Usage: /plan <task>")
        elif self.app._run_active:
            self.app._write("A run is already active. Use /cancel before starting another task.")
        else:
            self.app._write(f"> {task} (plan only)")
            self.app._run_active = True
            self.app._set_running(True)
            self.app.run_worker(self.app.runner.ask(task, plan_only=True), exclusive=False)

    def connect_remote(self, target: str) -> None:
        from devx.config import Settings
        target = target.strip()
        if not target:
            self.app._write(
                "Usage: /remote connect <ssh-uri-or-name> "
                "(e.g. ssh://user@host:port/path, user@host:/path, or a saved connection name)"
            )
            return
        old_backend = getattr(self.app, "_remote_backend", None)
        backend = None
        try:
            from devx.harness.ssh_backend import SshWorkspaceBackend
            from devx.harness.ssh_connections import resolve_ssh_config

            settings = Settings.load()
            cfg = resolve_ssh_config(
                target,
                key_filename=getattr(settings, "ssh_key_path", "") or None,
                known_hosts=getattr(settings, "ssh_known_hosts", "") or None,
                allow_unknown_host_keys=getattr(settings, "ssh_allow_unknown_keys", False) or None,
            )
            backend = SshWorkspaceBackend(cfg)

            # Actually establish the connection before swapping so a failed
            # connect leaves the previous backend and state intact. The
            # constructor only stores config; ``ensure_connected`` performs the
            # real SSH handshake and host-key verification.
            backend.ensure_connected()

            # Swap in the verified backend before closing the old one.
            self.app._remote_backend = backend
            self.app._remote_ssh = target
            object.__setattr__(settings, "remote_ssh", target)
            if old_backend is not None:
                try:
                    old_backend.close()
                except Exception:
                    pass
            update_workspace = getattr(self.app, "update_workspace_status", None)
            if callable(update_workspace):
                update_workspace()
            self.app.query_one("#status-text", Static).update(f"● remote: {cfg.host}:{cfg.remote_path}")
            self.app._write(f"Connected remote SSH workspace: {cfg.username}@{cfg.host}:{cfg.remote_path}")
        except Exception as exc:
            # Keep the previous backend/state intact on failure; close the
            # unverified new backend so transports don't leak.
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass
            self.app._write(f"Remote connection error: {exc}")

    def disconnect_remote(self) -> None:
        from devx.config import Settings
        if getattr(self.app, "_remote_backend", None) is not None:
            try:
                self.app._remote_backend.close()
            except Exception:
                pass
            self.app._remote_backend = None
        self.app._remote_ssh = ""
        settings = Settings.load()
        object.__setattr__(settings, "remote_ssh", "")
        update_workspace = getattr(self.app, "update_workspace_status", None)
        if callable(update_workspace):
            update_workspace()
        self.app.query_one("#status-text", Static).update("● ready")
        self.app._write("Disconnected remote workspace. Reverted to local workspace.")

    def run_review(self, focus: str = "all") -> None:
        from devx.config import Settings
        from devx.harness.permissions import PermissionPolicy
        from devx.harness.tools import WorkspaceTools
        from devx.review.reviewer import CodeReviewer

        settings = Settings.load()
        backend = getattr(self.app, "_remote_backend", None)
        tools = WorkspaceTools(PermissionPolicy.from_settings(settings), backend=backend)
        diff_res = tools.git_diff()
        if not diff_res.ok or not diff_res.output.strip():
            self.app._write("No uncommitted git changes to review.")
            return

        self.app._write("🔍 Running multi-perspective code review...")
        rev = CodeReviewer(settings)
        report = rev.review_diff(diff_res.output, focus=focus)
        saved = rev.save_report(report, name="tui")
        self.app._write(f"{report.to_markdown()}\n*Report saved to {saved}*")

    def run_design(self, kind: str = "flowchart", focus: str = "all") -> None:
        from devx.config import Settings
        from devx.design.architect import ArchitectureEngine

        settings = Settings.load()
        engine = ArchitectureEngine(settings)
        rendered = engine.generate_diagram(kind=kind or "flowchart", focus=focus)
        self.app._write(f"```mermaid\n{rendered}\n```")

    def create_adr(self, title: str) -> None:
        from devx.config import Settings
        from devx.design.architect import ArchitectureEngine

        if not title:
            self.app._write("Usage: /adr <title>")
            return

        settings = Settings.load()
        engine = ArchitectureEngine(settings)
        record, path = engine.create_adr(
            title=title,
            context=f"Architecture context for {title}.",
            decision="Adopted proposed architectural decision.",
            consequences="Maintains clean boundaries and ensures testability.",
        )
        self.app._write(f"Created ADR-{record.number:04d}: `{path}`")

    def run_test(self, action: str = "impact", target: str = "") -> None:
        from devx.config import Settings
        from devx.test_engine.smart_runner import SmartTestRunner

        settings = Settings.load()
        runner = SmartTestRunner(settings)

        if action == "flaky":
            if not target:
                self.app._write("Usage: /test flaky <test_path>")
                return
            self.app._write(f"Probing {target} for flakiness (3 runs)...")
            rep = runner.check_flakiness(target, runs=3)
            self.app._write(f"Flakiness check: {rep.passes}/{rep.total_runs} passed ({rep.pass_rate:.1f}%). Flaky: {rep.is_flaky}.")
        else:
            impacted = runner.get_impacted_tests([target] if target else None)
            if not impacted:
                self.app._write("No impacted test files detected for recent changes.")
            else:
                self.app._write(f"Impacted test files ({len(impacted)}):\n" + "\n".join(f"- {t}" for t in impacted))

    def sync_files(self, action: str = "diff") -> None:
        from pathlib import Path
        from devx.harness.dual_context import DualWorkspaceBackend
        from devx.harness.local_backend import LocalWorkspaceBackend
        from devx.harness.sync import DualContextSyncEngine

        remote_backend = getattr(self.app, "_remote_backend", None)
        if remote_backend is None:
            self.app._write("Please connect to a remote SSH workspace first using /remote connect or Ctrl+S.")
            return

        local_backend = LocalWorkspaceBackend(getattr(self.app, "_workspace", Path.cwd()))
        dual = DualWorkspaceBackend(local_backend, remote_backend)
        engine = DualContextSyncEngine(dual)

        clean_act = action.strip().lower() or "diff"
        if clean_act in {"diff", ""}:
            from devx.tui.components.ssh_modal import SyncModal
            self.app.push_screen(SyncModal(self.app))
        elif clean_act.startswith("push"):
            target_path = clean_act.partition(" ")[2].strip()
            if target_path:
                ok = engine.push_file(target_path)
                self.app._write(f"Push {target_path}: {'Success' if ok else 'Failed'}")
            else:
                diffs = engine.diff_all()
                res = engine.sync_batch([p for p, _ in diffs], direction="push")
                self.app._write(f"Pushed {sum(1 for v in res.values() if v)} of {len(res)} changed files to remote.")
        elif clean_act.startswith("pull"):
            target_path = clean_act.partition(" ")[2].strip()
            if target_path:
                ok = engine.pull_file(target_path)
                self.app._write(f"Pull {target_path}: {'Success' if ok else 'Failed'}")
            else:
                diffs = engine.diff_all()
                res = engine.sync_batch([p for p, _ in diffs], direction="pull")
                self.app._write(f"Pulled {sum(1 for v in res.values() if v)} of {len(res)} changed files from remote.")

    def list_remote_sessions(self) -> None:
        from devx.harness.remote_client import RemoteSessionClient

        remote_backend = getattr(self.app, "_remote_backend", None)
        if remote_backend is None:
            self.app._write("Please connect to a remote SSH workspace first.")
            return

        client = RemoteSessionClient(remote_backend)
        sessions = client.list_sessions()
        if not sessions:
            self.app._write("No active or saved sessions found on remote host.")
            return

        lines = ["Remote VPS Sessions:"]
        for s in sessions:
            badge = "🟢 RUNNING" if s.is_active else f"⚪ {s.status.upper()}"
            lines.append(f"  • [{badge}] {s.session_id[:8]} - {s.task[:40]} (step {s.current_step})")
        self.app._write("\n".join(lines))

    def attach_remote_session(self, session_id: str) -> None:
        from devx.harness.remote_client import InvalidRemoteSessionId, RemoteSessionClient

        remote_backend = getattr(self.app, "_remote_backend", None)
        if remote_backend is None:
            self.app._write("Please connect to a remote SSH workspace first.")
            return

        client = RemoteSessionClient(remote_backend)
        try:
            session = client.get_session(session_id)
            if not session:
                self.app._write(f"Remote session not found: {session_id}")
                return
            events = client.get_events(session_id)
        except InvalidRemoteSessionId as exc:
            self.app._write(f"Invalid remote session id: {exc}")
            return
        except Exception as exc:
            self.app._write(f"Could not attach to remote session: {exc}")
            return
        self.app._write(f"Attached to remote session {session_id[:8]} ({session.status}). Past events: {len(events)}")
        for ev in events[-10:]:
            self.app._write(f"  [remote {ev.get('type')}]: {ev.get('data')}")

    def launch_remote_session(self, prompt: str) -> None:
        from devx.harness.remote_runner import launch_remote_session

        remote_backend = getattr(self.app, "_remote_backend", None)
        if remote_backend is None:
            self.app._write("Please connect to a remote SSH workspace first.")
            return

        try:
            sid, pid = launch_remote_session(remote_backend, prompt, approve_all=False)
            self.app._write(f"🚀 Launched detached remote session on VPS!\nSession ID: {sid}\nRemote PID: {pid}\nThe session runs autonomously. Use /remote attach {sid[:8]} or /remote sessions to inspect.")
        except Exception as exc:
            self.app._write(f"Failed to launch remote session: {exc}")
