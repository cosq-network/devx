"""Smoke tests for the health CLI command."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

try:
    import typer
    from typer.testing import CliRunner
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]
    CliRunner = None  # type: ignore[assignment]


pytestmark = pytest.mark.skipif(typer is None, reason="CLI extra not installed")


def test_health_json_smoke(tmp_path):
    from devx.cli.app import app

    # Mock to avoid external checks
    class FakeResult:
        component = "test"
        status = "healthy"
        details = {}
        latency_ms = 1.0

    with patch("devx.observability.run_health_checks", return_value=[FakeResult()]), patch(
        "devx.observability.get_overall_health", return_value="healthy"
    ), patch("devx.observability.configure_logging"):
        with patch("devx.config.Settings.load") as mock_load:
            mock_settings = mock_load.return_value
            mock_settings.validate.return_value = None
            runner = CliRunner()
            result = runner.invoke(app, ["health", "--json"])
            assert result.exit_code == 0
            data = json.loads(result.output)
            assert "status" in data
            assert "checks" in data
