"""Health CLI command."""

from __future__ import annotations

import json

import typer


def register_health_command(app: typer.Typer) -> None:
    @app.command()
    def health(
        json_output: bool = typer.Option(False, "--json"),  # type: ignore[attr-defined]
        json_logs: bool = typer.Option(False, "--json-logs"),  # type: ignore[attr-defined]
    ) -> None:
        """Run health checks on all system components."""
        from devx.config import Settings
        from devx.observability import configure_logging, get_overall_health, run_health_checks

        settings = Settings.load()
        settings.validate()
        configure_logging(level=30, json_output=json_logs)  # WARNING level for health checks
        results = run_health_checks(settings)
        overall = get_overall_health(results)

        if json_output:
            output = {
                "status": overall,
                "checks": [
                    {
                        "component": r.component,
                        "status": r.status,
                        "details": r.details,
                        "latency_ms": r.latency_ms,
                    }
                    for r in results
                ],
            }
            print(json.dumps(output))
        else:
            print(f"Overall status: {overall}")
            for r in results:
                status_icon = {"healthy": "[ok]", "degraded": "[warn]", "unhealthy": "[err]"}.get(r.status, "?")
                latency = f" ({r.latency_ms:.1f}ms)" if r.latency_ms else ""
                print(f"  {status_icon} {r.component}: {r.status}{latency}")
                if r.details:
                    for k, v in r.details.items():
                        print(f"      {k}: {v}")
