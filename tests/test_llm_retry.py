"""Tests for LLM retry/rate-limit helpers."""
from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from devx.llm import ModelRateLimitError, RetryPolicy, _is_rate_limit_error, _is_retryable_error, invoke_with_retry


def test_is_rate_limit_error_detects_common_patterns():
    assert _is_rate_limit_error(Exception("Rate limit exceeded"))
    assert _is_rate_limit_error(Exception("HTTP 429 Too Many Requests"))
    assert _is_rate_limit_error(Exception("quota exceeded for this model"))
    assert not _is_rate_limit_error(Exception("connection reset by peer"))


def test_is_retryable_error_includes_502_and_timeouts():
    assert _is_retryable_error(Exception("502 Bad Gateway"))
    assert _is_retryable_error(TimeoutError("timed out"))
    assert _is_retryable_error(ConnectionError("conn refused"))


def test_invoke_with_retry_succeeds_after_retryable_failure():
    model = Mock()
    model.invoke.side_effect = [TimeoutError("timeout"), Mock(content="ok")]
    with patch("devx.llm.time.sleep"), patch("devx.llm.record_response_usage"):
        resp = invoke_with_retry(model, "hi", provider="test", attempts=3, base_delay=0.01)
    assert getattr(resp, "content", None) == "ok"
    assert model.invoke.call_count == 2


def test_invoke_with_retry_raises_model_rate_limit_when_circuit_open(monkeypatch):
    import time
    from devx.llm import CircuitBreaker, CircuitState

    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=9999)
    cb._state = CircuitState.OPEN
    cb._last_failure_time = time.time()
    model = Mock()
    with patch("devx.llm.record_response_usage"):
        with pytest.raises(ModelRateLimitError):
            invoke_with_retry(model, "hi", provider="test", circuit_breaker=cb)
    model.invoke.assert_not_called()
