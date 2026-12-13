"""SSH CLI subcommands."""

from __future__ import annotations

import typer


def register_ssh_commands(app: typer.Typer) -> None:
    ssh_app = typer.Typer(help="Manage saved SSH connections.")
    app.add_typer(ssh_app, name="ssh")

    @ssh_app.command(name="list")
    def ssh_list() -> None:
        """List all saved SSH connections."""
        from devx.harness.ssh_connections import SavedConnectionsStore

        conns = SavedConnectionsStore().load_all()
        if not conns:
            typer.echo("No saved SSH connections found in ~/.devx/connections.json.")
            return
        typer.echo("Saved SSH Connections:")
        for c in conns:
            typer.echo(f"  - {c.name} ({c.id}) -> {c.to_uri()}")

    @ssh_app.command(name="add")
    def ssh_add(
        name: str,
        host: str,
        port: int = typer.Option(22, "--port", "-p"),  # type: ignore[attr-defined]
        user: str = typer.Option("root", "--user", "-u"),  # type: ignore[attr-defined]
        path: str = typer.Option(".", "--path"),  # type: ignore[attr-defined]
        key: str | None = typer.Option(None, "--key", "-k"),  # type: ignore[attr-defined]
    ) -> None:
        """Add or update a saved SSH connection."""
        from devx.harness.ssh_connections import SavedConnectionsStore, SavedSSHConnection

        store = SavedConnectionsStore()
        conn_id = name.lower().replace(" ", "-")
        conn = SavedSSHConnection(
            id=conn_id,
            name=name,
            host=host,
            port=port,
            username=user,
            remote_path=path,
            key_filename=key,
        )
        store.save(conn)
        typer.echo(f"Saved connection '{name}' ({conn.to_uri()}).")

    @ssh_app.command(name="remove")
    def ssh_remove(name_or_id: str) -> None:
        """Remove a saved SSH connection."""
        from devx.harness.ssh_connections import SavedConnectionsStore

        store = SavedConnectionsStore()
        if store.delete(name_or_id):
            typer.echo(f"Removed SSH connection '{name_or_id}'.")
        else:
            typer.echo(f"SSH connection '{name_or_id}' not found.")

    @ssh_app.command(name="test")
    def ssh_test(name_or_id: str) -> None:
        """Test connectivity and measure latency to a saved SSH connection."""
        from devx.config import Settings
        from devx.harness.ssh_connections import SavedConnectionsStore

        settings = Settings.load()
        store = SavedConnectionsStore()
        conn = store.get(name_or_id)
        if not conn:
            typer.echo(f"SSH connection '{name_or_id}' not found.")
            raise typer.Exit(1)
        typer.echo(f"Testing connection to {conn.name} ({conn.host}:{conn.port})...")
        ok, msg, latency = store.test_connection(
            conn,
            key_filename=settings.ssh_key_path or None,
            known_hosts=settings.ssh_known_hosts or None,
            allow_unknown_host_keys=(settings.ssh_allow_unknown_keys or None),
        )
        if ok:
            typer.echo(f"PASS: {msg} (Latency: {latency} ms)")
        else:
            typer.echo(f"FAIL: {msg} (Latency: {latency} ms)")
            raise typer.Exit(1)
