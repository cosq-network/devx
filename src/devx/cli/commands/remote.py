"""Remote CLI subcommands."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import typer


def register_remote_commands(app: typer.Typer, load_settings_fn: Callable[[], Any]) -> None:
    remote_app = typer.Typer(help="Manage and run remote VPS sessions.")
    app.add_typer(remote_app, name="remote")

    def _resolve_remote_backend(remote: str | None):
        from devx.harness.ssh_backend import SshWorkspaceBackend
        from devx.harness.ssh_connections import resolve_ssh_config

        settings = load_settings_fn()
        target = remote or getattr(settings, "remote_ssh", None)
        if not target:
            typer.echo("Error: specify --remote <uri-or-name> or configure DEVX_REMOTE_SSH.")
            raise typer.Exit(1)
        cfg = resolve_ssh_config(
            target,
            key_filename=getattr(settings, "ssh_key_path", "") or None,
            known_hosts=getattr(settings, "ssh_known_hosts", "") or None,
            allow_unknown_host_keys=getattr(settings, "ssh_allow_unknown_keys", False) or None,
        )
        return SshWorkspaceBackend(cfg)

    @remote_app.command(name="list")
    def remote_list(remote: str | None = typer.Option(None, "--remote", "-r", help="SSH URI or saved connection name")) -> None:  # type: ignore[attr-defined]
        """List sessions running on remote VPS."""
        from devx.harness.remote_client import RemoteSessionClient

        backend = _resolve_remote_backend(remote)
        client = RemoteSessionClient(backend)
        sessions = client.list_sessions()
        if not sessions:
            typer.echo("No sessions found on remote VPS.")
            return
        typer.echo("Remote VPS Sessions:")
        for s in sessions:
            badge = "RUNNING" if s.is_active else s.status.upper()
            typer.echo(
                f"  • [{badge}] {s.session_id[:8]} - {s.task[:40]} "
                f"(step {s.current_step}/{s.max_iterations})"
            )

    @remote_app.command(name="launch")
    def remote_launch(
        prompt: str,
        remote: str | None = typer.Option(None, "--remote", "-r", help="SSH URI or saved connection name"),  # type: ignore[attr-defined]
        approve_all: bool = typer.Option(False, "--approve-all", help="Auto-approve remote actions; use only on a trusted isolated host"),  # type: ignore[attr-defined]
        max_iterations: int = typer.Option(8, "--max-iterations", help="Maximum agent iterations (default: 8)"),  # type: ignore[attr-defined]
    ) -> None:
        """Launch a detached agent session on an SSH host (Python 3 required there)."""
        from devx.harness.remote_runner import launch_remote_session

        backend = _resolve_remote_backend(remote)
        sid, pid = launch_remote_session(backend, prompt, approve_all=approve_all, max_iterations=max_iterations)
        typer.echo(f"Launched detached session on remote VPS!\nSession ID: {sid}\nRemote PID: {pid}")

    @remote_app.command(name="attach")
    def remote_attach(
        session_id: str,
        remote: str | None = typer.Option(None, "--remote", "-r", help="SSH URI or saved connection name"),  # type: ignore[attr-defined]
    ) -> None:
        """Attach to a remote session and display progress/events."""
        from devx.harness.remote_client import InvalidRemoteSessionId, RemoteSessionClient

        backend = _resolve_remote_backend(remote)
        client = RemoteSessionClient(backend)
        try:
            session = client.get_session(session_id)
        except InvalidRemoteSessionId as exc:
            typer.echo(f"Error: {exc}")
            raise typer.Exit(2) from exc
        if not session:
            typer.echo(f"Remote session '{session_id}' not found.")
            raise typer.Exit(1)
        typer.echo(f"Attached to session {session.session_id[:8]} (Status: {session.status})")
        events = client.get_events(session.session_id)
        typer.echo(f"Events ({len(events)}):")
        for ev in events[-15:]:
            typer.echo(f"  • {ev.get('type')}: {ev.get('data')}")
