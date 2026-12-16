"""Bounded, approval-gated diagnostics for supported Linux SSH hosts.

Commands in this module are constants. No command string supplied by a user or
model is ever passed to the remote system access boundary.
"""
from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from typing import Any

from devx.harness.runtime import CancellationToken, RunCancelled

_MAX_OUTPUT = 24_000
_REDACTIONS = (
    re.compile(r"(?im)^(.*?\b[A-Za-z0-9_.-]*(?:password|passwd|passphrase|secret|token|api[_-]?key|credential|private[_-]?key)[A-Za-z0-9_.-]*\b\s*[=:]\s*).+$"),
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)\S+"),
    re.compile(r"(?i)(://[^:/\s]+:)[^@/\s]+(@)"),
    re.compile(r"(?i)(\"(?:auth|password|token|secret|api_key)[^\"]*\"\s*:\s*\")[^\"]*(\")"),
    re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----"),
)


def redact(text: str) -> str:
    """Remove common secret values before results leave the diagnostic layer."""
    value = text
    for index, pattern in enumerate(_REDACTIONS):
        if index == 2:
            value = pattern.sub(r"\1[REDACTED]\2", value)
        elif index == 3:
            value = pattern.sub(r"\1[REDACTED]\2", value)
        elif index == 4:
            value = pattern.sub("[REDACTED PRIVATE KEY]", value)
        else:
            value = pattern.sub(r"\1[REDACTED]", value)
    return value[:4_000]


# Name, reason, exact argv, sensitivity, evidence resource, operation type.
_BASE_CHECKS: tuple[tuple[str, str, list[str], bool, str], ...] = (
    ("host health", "Inspect filesystem capacity", ["df", "-hP"], False, "filesystem usage"),
    ("memory", "Inspect memory and swap usage", ["free", "-h"], False, "memory usage"),
    ("load and uptime", "Inspect load average and uptime", ["uptime"], False, "host load"),
    ("failed units", "List failed systemd units", ["systemctl", "--no-pager", "--failed"], False, "systemd units"),
    ("network", "Inspect addresses and routes", ["ip", "-brief", "address"], False, "network interfaces"),
    ("listening ports", "Inspect listening sockets", ["ss", "-lntup"], False, "listening sockets"),
    ("nginx status", "Check whether nginx is active (status only; no journal excerpt)", ["systemctl", "is-active", "nginx"], False, "nginx"),
    ("nginx validation", "Validate nginx configuration", ["nginx", "-t"], False, "nginx configuration"),
    ("docker status", "Check whether Docker is active (status only; no journal excerpt)", ["systemctl", "is-active", "docker"], False, "Docker"),
    ("docker info", "Inspect Docker daemon availability", ["docker", "info", "--format", "{{.ServerVersion}}"], False, "Docker daemon"),
    ("gitea status", "Check whether Gitea is active (status only; no journal excerpt)", ["systemctl", "is-active", "gitea"], False, "Gitea"),
    ("certbot expiry", "List certificate expiry summary", ["certbot", "certificates"], False, "certificates"),
    ("system journal", "Read recent system warnings (may expose operational details)", ["journalctl", "-p", "warning", "-n", "80", "--no-pager"], True, "system journal"),
)

# Each sensitive file operation is a fixed command and its own permission.
_SENSITIVE_READS: tuple[tuple[str, str, list[str], str], ...] = (
    ("nginx config", "Read nginx configuration; it may contain credentials or internal hostnames", ["sh", "-c", "for f in /etc/nginx/nginx.conf /etc/nginx/sites-enabled/*; do [ -f \"$f\" ] && { echo \"--- $f\"; sed -n '1,180p' \"$f\"; }; done"], "/etc/nginx"),
    ("service units", "Read systemd unit files; they may contain environment secrets", ["sh", "-c", "for f in /etc/systemd/system/nginx.service /etc/systemd/system/docker.service /etc/systemd/system/gitea.service; do [ -f \"$f\" ] && { echo \"--- $f\"; sed -n '1,160p' \"$f\"; }; done"], "/etc/systemd/system"),
    ("Gitea config", "Read Gitea configuration; it may contain database credentials and signing secrets", ["sh", "-c", "for f in /etc/gitea/app.ini /etc/gitea/gitea.ini /var/lib/gitea/custom/conf/app.ini; do [ -f \"$f\" ] && { echo \"--- $f\"; sed -E 's/^([[:space:]]*(PASSWD|PASSWORD|SECRET|TOKEN|JWT_SECRET|INTERNAL_TOKEN)[[:space:]]*=).*/\\1 [REDACTED]/I' \"$f\"; }; done"], "/etc/gitea"),
    ("Docker config", "Read Docker daemon configuration; it may contain registry credentials", ["sh", "-c", "if [ -f /etc/docker/daemon.json ]; then sed -E 's/(\"(auth|password|token|secret)[^\"]*\"[[:space:]]*:[[:space:]]*)\"[^\"]*\"/\\1\"[REDACTED]\"/Ig' /etc/docker/daemon.json; fi"], "/etc/docker/daemon.json"),
    ("Certbot renewal config", "Read Certbot renewal settings; paths may reveal account or deployment details", ["sh", "-c", "for f in /etc/letsencrypt/renewal/*.conf; do [ -f \"$f\" ] && { echo \"--- $f\"; sed -n '1,120p' \"$f\"; }; done"], "/etc/letsencrypt/renewal"),
)

_HOST_PROBE = ["sh", "-c", "cat /etc/os-release 2>/dev/null; printf '\\n--SYSTEMD--\\n'; command -v systemctl || true; printf '\\n--TOOLS--\\n'; for x in nginx docker gitea certbot yum dnf apt-get; do command -v $x 2>/dev/null || true; done"]
_ALLOWLISTED_COMMANDS = {
    tuple(argv) for _, _, argv, *_ in (*_BASE_CHECKS, *_SENSITIVE_READS)
} | {
    tuple(_HOST_PROBE),
    ("systemctl", "reload", "nginx"),
    ("systemctl", "is-active", "nginx"),
}


def _call(
    backend: Any,
    argv: list[str],
    cancellation: CancellationToken,
    approve: Callable[[str, str], bool] | None = None,
    *,
    reason: str = "",
    allow_sudo: bool = False,
) -> tuple[bool, str]:
    """Run a literal allowlisted operation and optionally request sudo -n."""
    if tuple(argv) not in _ALLOWLISTED_COMMANDS:
        raise ValueError("Remote system operation is not allowlisted")
    cancellation.raise_if_cancelled()
    result = backend.run_command(argv, timeout=30, cancellation=cancellation, max_bytes=_MAX_OUTPUT)
    output = redact((result.output or "").strip()[-_MAX_OUTPUT:])
    denied = not result.ok and bool(re.search(r"(?i)(permission denied|operation not permitted|must be root|access denied|insufficient permissions|not authorized)", output))
    if denied and allow_sudo and approve is not None:
        sudo_argv = ["sudo", "-n", "--", *argv]
        if approve(
            f"Retry with root privileges: {reason or 'this operation needs additional access'}. "
            "It uses noninteractive sudo for this operation only and may expose protected data.",
            shlex.join(sudo_argv),
        ):
            cancellation.raise_if_cancelled()
            result = backend.run_command(sudo_argv, timeout=30, cancellation=cancellation, max_bytes=_MAX_OUTPUT)
            output = redact((result.output or "").strip()[-_MAX_OUTPUT:])
    return bool(result.ok), output


def _finding(check: str, status: str, detail: str, *, severity: str = "info", resource: str = "host", cause: str = "Unknown", next_step: str = "Review the evidence") -> dict[str, str]:
    return {"check": check, "status": status, "severity": severity, "resource": resource, "evidence": redact(detail), "likely_cause": cause, "next_step": next_step, "detail": redact(detail)}


def identify_host(backend: Any, approve: Callable[[str, str], bool], cancellation: CancellationToken) -> dict[str, str]:
    """Identify release and systemd support using the first approved probe."""
    argv = ["sh", "-c", "cat /etc/os-release 2>/dev/null; printf '\\n--SYSTEMD--\\n'; command -v systemctl || true; printf '\\n--TOOLS--\\n'; for x in nginx docker gitea certbot yum dnf apt-get; do command -v $x 2>/dev/null || true; done"]
    target = shlex.join(argv)
    if not approve("Identify OS release, systemd, and installed supported tools", target):
        return {"os": "unknown", "family": "unsupported", "systemd": "unknown", "detail": "Host identification permission was declined"}
    try:
        ok, output = _call(backend, argv, cancellation)
    except (RunCancelled, ConnectionError):
        raise
    except Exception as exc:
        return {"os": "unknown", "family": "unsupported", "systemd": "unknown", "detail": redact(str(exc))}
    fields: dict[str, str] = {}
    before, _, after = output.partition("--SYSTEMD--")
    for line in before.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields[key.strip()] = value.strip().strip('"')
    os_id = fields.get("ID", "").lower()
    like = fields.get("ID_LIKE", "").lower()
    systemd = "yes" if "systemctl" in after else "no"
    supported = os_id in {"ubuntu", "debian", "amzn", "amazon"} or bool({"debian", "ubuntu"} & set(like.split()))
    family = "debian" if os_id in {"ubuntu", "debian"} or "debian" in like else "amazon" if os_id in {"amzn", "amazon"} else "unsupported"
    version = fields.get("VERSION_ID", "")
    label = f"{fields.get('NAME', os_id or 'Unknown OS')} {version}".strip()
    if not ok:
        return {"os": label, "family": family if supported else "unsupported", "systemd": systemd, "detail": "OS probe returned a nonzero status"}
    if not supported or systemd != "yes":
        return {"os": label, "family": "unsupported", "systemd": systemd, "detail": "Unsupported OS family or systemd unavailable; distro-specific checks were not selected"}
    return {"os": label, "family": family, "systemd": systemd, "detail": "Supported host identified"}


def run_remote_diagnostics(backend: object, approve: Callable[[str, str], bool], *, include_configs: bool = False, audit: Callable[[dict[str, str]], None] | None = None, cancellation: CancellationToken | None = None) -> list[dict[str, str]]:
    """Run one approved bounded operation at a time and return structured findings."""
    results: list[dict[str, str]] = []
    cancellation = cancellation or CancellationToken()
    host = identify_host(backend, approve, cancellation)
    host_finding = _finding("host identification", "ok" if host["family"] != "unsupported" else "warning", host["detail"] + ": " + host["os"], resource="/etc/os-release", severity="warning" if host["family"] == "unsupported" else "info", next_step="Use Ubuntu, Debian, or Amazon Linux with systemd" if host["family"] == "unsupported" else "Continue with selected checks")
    results.append(host_finding)
    if audit:
        audit({"check": "host identification", "status": host_finding["status"], "resource": "/etc/os-release"})
    if host["family"] == "unsupported":
        return results

    for name, reason, argv, _sensitive, resource in _BASE_CHECKS:
        target = shlex.join(argv)
        if not approve(reason, target):
            finding = _finding(name, "skipped", "Permission not granted", resource=resource, next_step="Approve this check on a future run if needed")
        else:
            try:
                ok, output = _call(backend, argv, cancellation, approve, reason=reason, allow_sudo=True)
                status = "ok" if ok else "warning"
                finding = _finding(name, status, output or ("No output; command may be unavailable" if not ok else "Command completed without output"), resource=resource, severity="info" if ok else "warning", cause="Command unavailable or check reported a problem" if not ok else "No issue detected by this check", next_step="Review the output and relevant service logs" if not ok else "No action indicated")
            except (RunCancelled, ConnectionError):
                raise
            except Exception as exc:
                finding = _finding(name, "warning", f"Check unavailable: {exc}", severity="warning", resource=resource, cause="Tool missing, insufficient access, or SSH error", next_step="Confirm the tool is installed and access is available")
        results.append(finding)
        if audit:
            audit({"check": name, "status": finding["status"], "resource": resource})

    if include_configs:
        for name, reason, argv, resource in _SENSITIVE_READS:
            target = shlex.join(argv)
            if not approve(reason, target):
                finding = _finding(name, "skipped", "Permission not granted", resource=resource, next_step="Approve this specific read on a future run if needed")
            else:
                try:
                    ok, output = _call(backend, argv, cancellation, approve, reason=reason, allow_sudo=True)
                    finding = _finding(name, "ok" if ok else "warning", output or "No matching configuration file or no output", resource=resource, severity="info" if ok else "warning", next_step="Review redacted output")
                except (RunCancelled, ConnectionError):
                    raise
                except Exception as exc:
                    finding = _finding(name, "warning", f"Read unavailable: {exc}", severity="warning", resource=resource, next_step="Check file availability and SSH permissions")
            results.append(finding)
            if audit:
                audit({"check": name, "status": finding["status"], "resource": resource})
    return results


def reload_nginx(backend: Any, approve: Callable[[str, str], bool], *, cancellation: CancellationToken | None = None) -> dict[str, str]:
    """Apply the sole v1 repair after an exact preview, then verify nginx status."""
    cancellation = cancellation or CancellationToken()
    reload_command = ["systemctl", "reload", "nginx"]
    if not approve(
        "Repair preview: reload nginx after its configuration passed nginx -t. "
        "This may briefly affect active connections.",
        shlex.join(reload_command),
    ):
        return {"status": "skipped", "detail": "Reload permission not granted"}
    ok, output = _call(
        backend, reload_command, cancellation, approve,
        reason="Apply the approved nginx reload", allow_sudo=True,
    )
    if not ok:
        return {"status": "error", "detail": output or "nginx reload failed"}

    verify_command = ["systemctl", "is-active", "nginx"]
    if not approve("Verify nginx is active after the reload", shlex.join(verify_command)):
        return {"status": "applied_unverified", "detail": "Reload completed; verification permission not granted"}
    verified, verification = _call(
        backend, verify_command, cancellation, approve,
        reason="Verify nginx state", allow_sudo=True,
    )
    return {
        "status": "ok" if verified and verification.strip() == "active" else "warning",
        "detail": verification or ("nginx is active" if verified else "nginx reload completed but verification failed"),
    }

