from __future__ import annotations

import io
import json
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from typer.testing import CliRunner

from devx.auth.callback import OAuthCallbackServer
from devx.auth.openrouter import (
    OpenRouterOAuthError,
    build_openrouter_auth_url,
    exchange_openrouter_code,
    login_openrouter,
    parse_manual_code,
)
from devx.auth.pkce import code_challenge_s256, generate_code_verifier
from devx.cli.app import app


runner = CliRunner()


class TestPkce:
    def test_generate_code_verifier_length_and_charset(self):
        verifier = generate_code_verifier(64)
        assert len(verifier) == 64
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        assert set(verifier).issubset(allowed)

    def test_generate_code_verifier_rejects_bad_length(self):
        with pytest.raises(ValueError):
            generate_code_verifier(10)
        with pytest.raises(ValueError):
            generate_code_verifier(200)

    def test_code_challenge_s256_is_urlsafe_no_padding(self):
        verifier = "a" * 43
        challenge = code_challenge_s256(verifier)
        assert "=" not in challenge
        assert "+" not in challenge
        assert "/" not in challenge
        # Known SHA256 base64url for 43 'a' chars
        assert len(challenge) > 10


class TestCallbackServer:
    def test_captures_code_and_returns_success(self):
        server = OAuthCallbackServer()
        url = server.start()
        try:
            with urlopen(f"{url}?code=test-code&state=abc", timeout=5) as resp:
                body = resp.read().decode("utf-8")
                assert resp.status == 200
                assert "sign-in complete" in body
            result = server.wait(timeout=2)
            assert result.code == "test-code"
            assert result.state == "abc"
            assert result.error is None
        finally:
            server.stop()

    def test_missing_code_is_error(self):
        server = OAuthCallbackServer()
        url = server.start()
        try:
            try:
                urlopen(f"{url}?error=access_denied&error_description=Denied", timeout=5)
            except HTTPError as exc:
                assert exc.code == 400
            result = server.wait(timeout=2)
            assert result.code is None
            assert "Denied" in result.error
        finally:
            server.stop()

    def test_404_for_non_callback_path(self):
        server = OAuthCallbackServer()
        url = server.start()
        try:
            with pytest.raises(Exception):
                urlopen(f"{url.replace('/callback', '/nope')}", timeout=5)
        finally:
            server.stop()

    def test_callback_url_is_loopback(self):
        server = OAuthCallbackServer()
        url = server.start()
        try:
            assert url.startswith("http://127.0.0.1:")
        finally:
            server.stop()


class TestOpenRouterHelpers:
    def test_build_auth_url(self):
        url = build_openrouter_auth_url(
            callback_url="http://127.0.0.1:12345/callback",
            code_challenge="challenge123",
        )
        assert url.startswith("https://openrouter.ai/auth?")
        assert "callback_url=http%3A%2F%2F127.0.0.1%3A12345%2Fcallback" in url
        assert "code_challenge=challenge123" in url
        assert "code_challenge_method=S256" in url

    def test_parse_manual_code_variants(self):
        assert parse_manual_code("abc12345def") == "abc12345def"
        assert (
            parse_manual_code("http://127.0.0.1:3000/callback?code=abc12345def&state=x")
            == "abc12345def"
        )
        assert parse_manual_code("/callback?code=abc12345def") == "abc12345def"
        assert parse_manual_code("") is None
        assert parse_manual_code("not a code") is None

    def test_exchange_code_success(self, monkeypatch):
        captured = {}

        class FakeResp:
            def read(self):
                return b'{"key":"sk-or-test-key"}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=30.0):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResp()

        monkeypatch.setattr("devx.auth.openrouter.urlopen", fake_urlopen)
        key = exchange_openrouter_code(code="auth-code", code_verifier="verifier-0123456789")
        assert key == "sk-or-test-key"
        assert captured["url"] == "https://openrouter.ai/api/v1/auth/keys"
        assert captured["body"] == {
            "code": "auth-code",
            "code_verifier": "verifier-0123456789",
            "code_challenge_method": "S256",
        }

    def test_exchange_code_http_error_does_not_leak_key(self, monkeypatch):
        def fake_urlopen(request, timeout=30.0):
            raise HTTPError(request.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b'{"error":"bad code"}'))

        monkeypatch.setattr("devx.auth.openrouter.urlopen", fake_urlopen)
        with pytest.raises(OpenRouterOAuthError) as excinfo:
            exchange_openrouter_code(code="c", code_verifier="v" * 43)
        msg = str(excinfo.value)
        assert "401" in msg
        assert "sk-" not in msg

    def test_exchange_code_missing_key(self, monkeypatch):
        class FakeResp:
            def read(self):
                return b'{"ok":true}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        monkeypatch.setattr("devx.auth.openrouter.urlopen", lambda *a, **k: FakeResp())
        with pytest.raises(OpenRouterOAuthError, match="did not return an API key"):
            exchange_openrouter_code(code="c", code_verifier="v" * 43)


class TestLoginOpenRouter:
    def test_login_openrouter_with_browser_callback(self, monkeypatch):
        opened = {}

        class FakeServer:
            def __init__(self, *args, **kwargs):
                self.port = 12345

            def start(self):
                return "http://127.0.0.1:12345/callback"

            def wait(self, timeout=300):
                from devx.auth.callback import CallbackResult

                return CallbackResult(code="auth-code")

            @property
            def result(self):
                from devx.auth.callback import CallbackResult

                return CallbackResult(code="auth-code")

            def stop(self):
                return None

        monkeypatch.setattr("devx.auth.openrouter.OAuthCallbackServer", FakeServer)
        monkeypatch.setattr("devx.auth.openrouter.webbrowser.open", lambda url, **k: opened.setdefault("url", url) or True)
        monkeypatch.setattr("devx.auth.openrouter.exchange_openrouter_code", lambda **k: "sk-or-test")
        monkeypatch.setattr("devx.auth.openrouter.generate_code_verifier", lambda *a, **k: "v" * 43)
        monkeypatch.setattr("devx.auth.openrouter.code_challenge_s256", lambda v: "challenge")

        result = login_openrouter(open_browser=True, timeout=5)
        assert result.api_key == "sk-or-test"
        assert opened["url"].startswith("https://openrouter.ai/auth?")
        assert "code_challenge=challenge" in opened["url"]

    def test_login_openrouter_manual_fallback(self, monkeypatch):
        class FakeServer:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                return "http://127.0.0.1:12345/callback"

            def wait(self, timeout=300):
                from devx.auth.callback import CallbackResult

                return CallbackResult(error="Timed out")

            @property
            def result(self):
                from devx.auth.callback import CallbackResult

                return CallbackResult(error="Timed out")

            def stop(self):
                return None

        monkeypatch.setattr("devx.auth.openrouter.OAuthCallbackServer", FakeServer)
        monkeypatch.setattr("devx.auth.openrouter.webbrowser.open", lambda *a, **k: True)
        monkeypatch.setattr("devx.auth.openrouter.exchange_openrouter_code", lambda **k: "sk-or-manual")
        monkeypatch.setattr("devx.auth.openrouter.generate_code_verifier", lambda *a, **k: "v" * 43)
        monkeypatch.setattr("devx.auth.openrouter.code_challenge_s256", lambda v: "challenge")

        result = login_openrouter(
            open_browser=True,
            timeout=1,
            manual_code_provider=lambda url: "manual-code",
        )
        assert result.api_key == "sk-or-manual"


class TestAuthCli:
    def test_auth_status(self, monkeypatch):
        from devx.config import Settings

        fake = Settings(provider="openrouter", model="openrouter/free", api_key="sk-or-abcdefghijkl", workspace=__import__("pathlib").Path.cwd())
        monkeypatch.setattr("devx.config.Settings.load", classmethod(lambda cls, **k: fake))
        result = runner.invoke(app, ["auth", "status"])
        assert result.exit_code == 0, result.output
        assert "Active provider: openrouter" in result.output
        assert "OpenRouter OAuth: configured" in result.output
        assert "API key: sk-o" in result.output
        assert "ijkl" in result.output

    def test_auth_logout_clears_key(self, monkeypatch, tmp_path):
        from devx.config import Settings
        from devx.configuration import UserConfig

        cfg_path = tmp_path / "config.env"
        cfg = UserConfig(cfg_path)
        cfg.update({"DEVX_PROVIDER": "openrouter", "DEVX_API_KEY": "sk-or-secret", "DEVX_MODEL": "openrouter/free"})
        monkeypatch.setattr("devx.configuration.UserConfig", lambda *a, **k: cfg)

        fake = Settings(provider="openrouter", model="openrouter/free", api_key="sk-or-secret", workspace=tmp_path)
        monkeypatch.setattr("devx.config.Settings.load", classmethod(lambda cls, **k: fake))

        result = runner.invoke(app, ["auth", "logout", "openrouter"])
        assert result.exit_code == 0, result.output
        assert "Removed OpenRouter API key" in result.output
        assert "DEVX_API_KEY" not in cfg_path.read_text(encoding="utf-8")

    def test_auth_login_openrouter_saves_key(self, monkeypatch, tmp_path):
        from devx.auth.openrouter import OpenRouterLoginResult
        from devx.configuration import UserConfig

        cfg_path = tmp_path / "config.env"
        cfg = UserConfig(cfg_path)
        monkeypatch.setattr("devx.configuration.UserConfig", lambda *a, **k: cfg)
        monkeypatch.setattr(
            "devx.auth.openrouter.login_openrouter",
            lambda **k: OpenRouterLoginResult(
                api_key="sk-or-new-key-12345",
                auth_url="https://openrouter.ai/auth?x=1",
                callback_url="http://127.0.0.1:1/callback",
            ),
        )

        result = runner.invoke(app, ["auth", "login", "openrouter", "--no-browser"])
        assert result.exit_code == 0, result.output
        assert "OpenRouter sign-in complete" in result.output
        text = cfg_path.read_text(encoding="utf-8")
        assert "DEVX_PROVIDER=openrouter" in text
        assert "DEVX_API_KEY=sk-or-new-key-12345" in text

    def test_auth_login_unsupported_provider(self):
        result = runner.invoke(app, ["auth", "login", "anthropic"])
        assert result.exit_code != 0
        assert "Only 'openrouter'" in result.output
