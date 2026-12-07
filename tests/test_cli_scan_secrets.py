"""Smoke tests for the scan-secrets CLI command."""

from __future__ import annotations

import pytest

try:
    import typer
    from typer.testing import CliRunner
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]
    CliRunner = None  # type: ignore[assignment]


pytestmark = pytest.mark.skipif(typer is None, reason="CLI extra not installed")


def test_scan_secrets_no_findings(tmp_path):
    (tmp_path / "clean.txt").write_text("hello world\n", encoding="utf-8")
    from devx.cli.app import app

    runner = CliRunner()
    result = runner.invoke(app, ["scan-secrets", str(tmp_path)])
    assert result.exit_code == 0
    assert "No secrets detected" in result.output
