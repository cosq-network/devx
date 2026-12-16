from __future__ import annotations

import shlex

from devx.harness.backend import BackendToolResult
from devx.harness.remote_diagnostics import (
    _BASE_CHECKS,
    _HOST_PROBE,
    _SENSITIVE_READS,
    redact,
    reload_nginx,
    run_remote_diagnostics,
)
from devx.harness.runtime import CancellationToken, RunCancelled


class FakeBackend:
    def __init__(self, responses: dict[tuple[str, ...], BackendToolResult] | None = None):
        self.responses = responses or {}
        self.calls: list[tuple[str, ...]] = []

    def run_command(self, command, *, timeout, cancellation, max_bytes):
        argv = tuple(command)
        self.calls.append(argv)
        cancellation.raise_if_cancelled()
        if argv == tuple(_HOST_PROBE):
            return BackendToolResult(True, 'NAME="Ubuntu"\nID=ubuntu\nVERSION_ID="24.04"\n--SYSTEMD--\n/usr/bin/systemctl\n--TOOLS--\n')
        return self.responses.get(argv, BackendToolResult(True, "active"))


def test_host_probe_approval_shows_exact_operation_and_denial_stops_checks():
    backend = FakeBackend()
    prompts: list[tuple[str, str]] = []

    def deny(reason: str, target: str) -> bool:
        prompts.append((reason, target))
        return False

    results = run_remote_diagnostics(backend, deny)

    assert len(prompts) == 1
    assert prompts[0][1] == " ".join(_HOST_PROBE) or prompts[0][1].startswith("sh -c ")
    assert results[0]["status"] == "warning"
    assert backend.calls == []


def test_sensitive_reads_are_individually_approved_and_privilege_uses_sudo_n():
    protected = _SENSITIVE_READS[0][2]
    backend = FakeBackend({tuple(protected): BackendToolResult(False, "Permission denied", 1)})
    prompts: list[str] = []

    def approve(reason: str, target: str) -> bool:
        prompts.append(target)
        return True

    run_remote_diagnostics(backend, approve, include_configs=True)

    assert prompts.count(shlex.join(protected)) == 1
    assert any(target.startswith("sudo -n --") for target in prompts)
    assert backend.calls.count(tuple(protected)) == 1
    assert backend.calls.count(("sudo", "-n", "--", *protected)) == 1


def test_cancellation_is_propagated_without_running_later_checks():
    token = CancellationToken()

    class CancellingBackend(FakeBackend):
        def run_command(self, command, **kwargs):
            if tuple(command) == tuple(_BASE_CHECKS[0][2]):
                self.calls.append(tuple(command))
                token.cancel()
                raise RunCancelled("cancelled")
            return super().run_command(command, **kwargs)

    backend = CancellingBackend()
    try:
        run_remote_diagnostics(backend, lambda *_: True, cancellation=token)
    except RunCancelled:
        pass
    else:
        raise AssertionError("cancellation should stop diagnostics")

    assert backend.calls == [tuple(_HOST_PROBE), tuple(_BASE_CHECKS[0][2])]


def test_secret_redaction_covers_prefixed_keys_journal_lines_and_urls():
    raw = (
        "Environment=AWS_SECRET_ACCESS_KEY=topsecret\n"
        "Dec 15 10:00 app password=cleartext\n"
        "url=https://user:pass123@example.invalid/path\n"
        '"auth": "encoded-value"\n'
    )
    redacted = redact(raw)

    for secret in ("topsecret", "cleartext", "pass123", "encoded-value"):
        assert secret not in redacted
    assert "[REDACTED]" in redacted


def test_nginx_reload_has_exact_preview_and_separate_verification_approval():
    backend = FakeBackend({
        ("systemctl", "reload", "nginx"): BackendToolResult(True, ""),
        ("systemctl", "is-active", "nginx"): BackendToolResult(True, "active"),
    })
    prompts: list[tuple[str, str]] = []

    def approve(reason: str, target: str) -> bool:
        prompts.append((reason, target))
        return True

    result = reload_nginx(backend, approve)

    assert [target for _, target in prompts] == [
        "systemctl reload nginx",
        "systemctl is-active nginx",
    ]
    assert result == {"status": "ok", "detail": "active"}
    assert backend.calls == [
        ("systemctl", "reload", "nginx"),
        ("systemctl", "is-active", "nginx"),
    ]


def test_nginx_reload_decline_does_not_run_command():
    backend = FakeBackend()
    result = reload_nginx(backend, lambda *_: False)

    assert result["status"] == "skipped"
    assert backend.calls == []
