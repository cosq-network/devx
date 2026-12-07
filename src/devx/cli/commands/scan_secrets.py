"""Scan-secrets CLI command."""

from __future__ import annotations

import json
from pathlib import Path

import typer


def register_scan_secrets_command(app: typer.Typer) -> None:
    @app.command("scan-secrets")
    def scan_secrets(
        target: str = typer.Argument(".", help="File or directory to scan"),  # type: ignore[attr-defined]
        json_output: bool = typer.Option(False, "--json"),  # type: ignore[attr-defined]
    ) -> None:
        """Scan files for potential secrets (API keys, tokens, private keys).

        Exits 1 when any potential secret is found, so the command can gate CI.
        """
        from devx.secrets import SecretHit, scan_file, scan_tree

        path = Path(target).expanduser()
        if path.is_dir():
            hits: list[tuple[str, SecretHit]] = scan_tree(path)
        elif path.is_file():
            hits = [(path.as_posix(), hit) for hit in scan_file(path)]
        else:
            raise typer.BadParameter(f"Path not found: {target}")  # type: ignore[attr-defined]

        if json_output:
            print(
                json.dumps(
                    [
                        {"file": rel, "kind": hit.kind, "line": hit.line, "snippet": hit.snippet}
                        for rel, hit in hits
                    ],
                    default=str,
                )
            )
        else:
            if not hits:
                print("No secrets detected")
            for rel, hit in hits:
                print(f"{rel}:{hit.line}  {hit.kind}  {hit.snippet}")
        if hits:
            raise typer.Exit(1)
