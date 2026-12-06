from __future__ import annotations

import base64
import hashlib
import secrets


def generate_code_verifier(length: int = 64) -> str:
    """Generate a URL-safe PKCE code verifier.

    RFC 7636 allows 43-128 chars from the unreserved set. We use secrets.token_urlsafe
    and trim to the requested length.
    """
    if length < 43 or length > 128:
        raise ValueError("code_verifier length must be between 43 and 128")
    # token_urlsafe(n) returns ~4/3*n chars; generate enough and trim.
    verifier = secrets.token_urlsafe(96)
    # Keep only unreserved chars [A-Z / a-z / 0-9 / "-" / "." / "_" / "~"]
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
    verifier = "".join(ch for ch in verifier if ch in allowed)
    while len(verifier) < length:
        verifier += secrets.choice(list(allowed))
    return verifier[:length]


def code_challenge_s256(code_verifier: str) -> str:
    """Compute a PKCE S256 code challenge (base64url-encoded, no padding)."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
