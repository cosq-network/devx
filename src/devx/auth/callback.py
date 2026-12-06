from __future__ import annotations

import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse


@dataclass
class CallbackResult:
    code: str | None = None
    error: str | None = None
    state: str | None = None


class OAuthCallbackServer:
    """Loopback-only HTTP server that captures a single OAuth callback.

    Security properties:
    - Binds to 127.0.0.1 only (never 0.0.0.0).
    - Accepts a single callback and stores only the code/error/state.
    - Does not log request bodies or secrets.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 0, callback_path: str = "/callback") -> None:
        self.host = host
        self.port = port
        self.callback_path = callback_path
        self._result = CallbackResult()
        self._event = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def result(self) -> CallbackResult:
        return self._result

    def _make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != outer.callback_path:
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(b"Not found")
                    return

                params = parse_qs(parsed.query)
                code = (params.get("code") or [None])[0]
                error = (params.get("error") or [None])[0]
                error_desc = (params.get("error_description") or [None])[0]
                state = (params.get("state") or [None])[0]

                outer._result.code = code
                outer._result.state = state
                if error:
                    outer._result.error = error_desc or error
                elif not code:
                    outer._result.error = "Missing authorization code in callback"

                body = outer._response_html(success=bool(code) and not error)
                encoded = body.encode("utf-8")
                self.send_response(200 if outer._result.code else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)
                outer._event.set()

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Suppress default stderr logging to avoid leaking callback URLs/codes.
                return

        return Handler

    @staticmethod
    def _response_html(*, success: bool) -> str:
        title = "devx sign-in complete" if success else "devx sign-in failed"
        message = (
            "You can close this window and return to devx."
            if success
            else "Sign-in did not complete. You can close this window and return to devx."
        )
        color = "#1a7f37" if success else "#b42318"
        return (
            "<!doctype html><html><head><meta charset='utf-8'><title>"
            f"{title}</title></head><body style='font-family:system-ui,sans-serif;"
            "padding:2rem;max-width:40rem;margin:2rem auto;line-height:1.5'>"
            f"<h2 style='color:{color}'>{title}</h2><p>{message}</p></body></html>"
        )

    def start(self) -> str:
        if self._server is not None:
            return self.callback_url
        handler = self._make_handler()
        self._server = ThreadingHTTPServer((self.host, self.port), handler)
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.callback_url

    @property
    def callback_url(self) -> str:
        return f"http://{self.host}:{self.port}{self.callback_path}"

    def wait(self, timeout: float = 300) -> CallbackResult:
        self._event.wait(timeout=max(1.0, float(timeout)))
        if not self._event.is_set() and not self._result.error:
            self._result.error = "Timed out waiting for OAuth callback"
        return self._result

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
            finally:
                server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
