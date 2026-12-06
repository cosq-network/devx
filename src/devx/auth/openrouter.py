from __future__ import annotations

import json
import webbrowser
from dataclasses import dataclass
from typing import Any, Callable, cast
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

from devx.auth.callback import OAuthCallbackServer
from devx.auth.pkce import code_challenge_s256, generate_code_verifier

OPENROUTER_AUTH_URL = "https://openrouter.ai/auth"
OPENROUTER_KEYS_URL = "https://openrouter.ai/api/v1/auth/keys"


class OpenRouterOAuthError(RuntimeError):
    """Raised when OpenRouter OAuth sign-in fails."""


@dataclass(frozen=True)
class OpenRouterLoginResult:
    api_key: str
    auth_url: str
    callback_url: str


def build_openrouter_auth_url(*, callback_url: str, code_challenge: str) -> str:
    """Build the OpenRouter OAuth PKCE authorization URL."""
    query = urlencode(
        {
            "callback_url": callback_url,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{OPENROUTER_AUTH_URL}?{query}"


def exchange_openrouter_code(
    *,
    code: str,
    code_verifier: str,
    endpoint: str = OPENROUTER_KEYS_URL,
    timeout: float = 30.0,
) -> str:
    """Exchange an OpenRouter OAuth authorization code for an API key."""
    if not code or not code.strip():
        raise OpenRouterOAuthError("Missing authorization code")
    if not code_verifier or not code_verifier.strip():
        raise OpenRouterOAuthError("Missing PKCE code verifier")

    payload = json.dumps(
        {
            "code": code.strip(),
            "code_verifier": code_verifier.strip(),
            "code_challenge_method": "S256",
        }
    ).encode("utf-8")
    request = Request(
        endpoint,
        data=payload,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "devx-coding-agent",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # nosec B310 - fixed OpenRouter endpoint
            body = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        detail = _safe_error_detail(exc)
        raise OpenRouterOAuthError(
            f"OpenRouter code exchange failed ({exc.code}){detail}"
        ) from exc
    except (URLError, OSError, ValueError) as exc:
        raise OpenRouterOAuthError(f"OpenRouter code exchange failed: {exc}") from exc

    try:
        data = json.loads(body)
    except ValueError as exc:
        raise OpenRouterOAuthError("OpenRouter code exchange returned invalid JSON") from exc

    if not isinstance(data, dict):
        raise OpenRouterOAuthError("OpenRouter code exchange returned an unexpected response")

    data = cast("dict[str, Any]", data)
    key = data.get("key") or data.get("api_key")
    if not isinstance(key, str) or not key.strip():
        # Do not include response body - it may contain sensitive data.
        raise OpenRouterOAuthError("OpenRouter code exchange did not return an API key")
    return key.strip()


def _safe_error_detail(exc: HTTPError) -> str:
    """Extract a safe, non-secret error detail from an HTTPError."""
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        return ""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    data = cast("dict[str, Any]", data)
    # Only surface generic error fields; never include keys/tokens.
    for field in ("error", "message", "detail", "error_description"):
        value = data.get(field)
        if isinstance(value, str) and value.strip():
            safe = value.strip().replace("\n", " ")[:200]
            lowered = safe.lower()
            if "sk-" in lowered or "key" in lowered and "api" in lowered:
                return ""
            return f": {safe}"
        if isinstance(value, dict):
            value = cast("dict[str, Any]", value)
            msg = value.get("message")
            if isinstance(msg, str) and msg.strip():
                safe = msg.strip().replace("\n", " ")[:200]
                return f": {safe}"
    return ""


def parse_manual_code(value: str) -> str | None:
    """Parse an authorization code from manual user input.

    Accepts a raw code, a full callback URL, or a query string containing `code=`.
    Returns None if no code can be found.
    """
    text = (value or "").strip()
    if not text:
        return None
    # Full URL or path+query
    if "code=" in text:
        try:
            parsed = urlparse(text)
            params = parse_qs(parsed.query)
            code = (params.get("code") or [None])[0]
            if isinstance(code, str) and code.strip():
                return code.strip()
        except Exception:
            pass
    # Raw code heuristic: avoid treating random sentences as codes, but accept
    # typical opaque auth codes.
    if "\n" in text or " " in text:
        return None
    if len(text) < 8:
        return None
    return text


def login_openrouter(
    *,
    open_browser: bool = True,
    timeout: float = 300.0,
    callback_port: int = 0,
    notify: Callable[[str], None] | None = None,
    manual_code_provider: Callable[[str], str | None] | None = None,
) -> OpenRouterLoginResult:
    """Run the OpenRouter OAuth PKCE flow.

    Starts a loopback callback server, opens the browser (unless disabled), waits for the
    callback, and exchanges the code for an API key. If a manual_code_provider is given,
    it is used as a fallback when the browser callback is unavailable or fails.
    """
    verifier = generate_code_verifier()
    challenge = code_challenge_s256(verifier)
    server = OAuthCallbackServer(port=callback_port)
    callback_url = server.start()
    auth_url = build_openrouter_auth_url(callback_url=callback_url, code_challenge=challenge)

    try:
        if notify:
            notify(auth_url)
        browser_opened = False
        if open_browser:
            try:
                browser_opened = bool(webbrowser.open(auth_url, new=1, autoraise=True))
            except Exception:
                browser_opened = False

        code: str | None = None
        if open_browser:
            if browser_opened or manual_code_provider is None:
                # Wait for the loopback callback. If no browser opened and no
                # manual prompt is available, still wait: the URL was printed
                # and the user may navigate to it themselves.
                result = server.wait(timeout=timeout)
                code = result.code
                if not code and manual_code_provider is not None:
                    code = manual_code_provider(auth_url)
            else:
                # The browser failed to open and we can prompt for a redirect
                # URL, so avoid blocking for the full callback timeout.
                code = manual_code_provider(auth_url)
        elif manual_code_provider is not None:
            # Browser was explicitly disabled (e.g. ``--no-browser``).
            code = manual_code_provider(auth_url)

        if not code:
            err = server.result.error or "OpenRouter sign-in was not completed"
            raise OpenRouterOAuthError(err)

        api_key = exchange_openrouter_code(code=code, code_verifier=verifier)
        return OpenRouterLoginResult(api_key=api_key, auth_url=auth_url, callback_url=callback_url)
    finally:
        server.stop()
