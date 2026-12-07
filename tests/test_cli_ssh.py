"""Smoke tests for the ssh CLI subcommands."""

from __future__ import annotations

import pytest

try:
    import typer
    from typer.testing import CliRunner
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]
    CliRunner = None  # type: ignore[assignment]


pytestmark = pytest.mark.skipif(typer is None, reason="CLI extra not installed")


def test_ssh_list_smoke():
    from devx.cli.app import app

    runner = CliRunner()
    result = runner.invoke(app, ["ssh", "list"])
    # Should not crash; may say "No saved SSH connections..." or list them
    assert result.exit_code == 0
    assert "SSH" in result.output or "connections" in result.output.lower() or result.output.strip() != ""
