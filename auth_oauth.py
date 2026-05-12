"""OAuth 2.0 Authorization Code Flow with PKCE for vendor-hosted ECAs.

Used when the service provider owns the External Client App and customers
authorize it at runtime via Salesforce's consent screen — no Setup-page
work in the customer's org.

The flow:
    1. Open the customer's browser to <login>/services/oauth2/authorize
    2. Customer logs into their org and approves the requested scopes
    3. Salesforce redirects to http://localhost:1717/callback?code=...
    4. We exchange the code for access + refresh tokens
    5. Tokens are cached to ./tokens.json (refresh_token persists for
       subsequent runs; access_token is refreshed on demand)
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from sf_client import DEFAULT_API_VERSION, DEFAULT_TIMEOUT, SalesforceSession

TOKEN_CACHE_PATH = Path("tokens.json")
DEFAULT_REDIRECT_PORT = 1717
DEFAULT_SCOPES = ("api", "refresh_token")

_SUCCESS_HTML = (
    b"<!doctype html><html><body style='font-family: sans-serif; padding: 2em'>"
    b"<h2>Authorization complete</h2>"
    b"<p>You can close this tab and return to the terminal.</p>"
    b"</body></html>"
)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def login_and_cache_tokens(
    *,
    login_url: str,
    client_id: str,
    client_secret: str,
    redirect_port: int = DEFAULT_REDIRECT_PORT,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
) -> dict[str, Any]:
    """Run the OAuth Authorization Code flow (with PKCE), cache tokens to disk."""
    redirect_uri = f"http://localhost:{redirect_port}/callback"
    state = secrets.token_urlsafe(24)
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())

    auth_url = login_url.rstrip("/") + "/services/oauth2/authorize?" + urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )

    captured: dict[str, str | None] = {"code": None, "state": None, "error": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            qs = parse_qs(urlparse(self.path).query)
            captured["code"] = qs.get("code", [None])[0]
            captured["state"] = qs.get("state", [None])[0]
            captured["error"] = qs.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(_SUCCESS_HTML)

        def log_message(self, *args, **kwargs):
            pass

    server = HTTPServer(("localhost", redirect_port), CallbackHandler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()

    print(f"Opening browser to authorize. If it doesn't open, visit:\n  {auth_url}")
    webbrowser.open(auth_url)
    thread.join(timeout=300)
    server.server_close()

    if captured["error"]:
        raise RuntimeError(f"Authorization denied: {captured['error']}")
    if captured["state"] != state:
        raise RuntimeError("OAuth state mismatch — possible CSRF; aborting.")
    if not captured["code"]:
        raise RuntimeError("No authorization code received (timed out?).")

    resp = requests.post(
        login_url.rstrip("/") + "/services/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": captured["code"],
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=DEFAULT_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(f"Token exchange failed ({resp.status_code}): {resp.text}")
    tokens = resp.json()
    _save_tokens(tokens)
    return tokens


def authenticate_with_cached_refresh_token(
    *,
    client_id: str,
    client_secret: str,
    api_version: str = DEFAULT_API_VERSION,
) -> SalesforceSession:
    """Use a cached refresh token to mint a fresh access token."""
    tokens = _load_tokens()
    if not tokens or not tokens.get("refresh_token"):
        raise RuntimeError(
            "No cached OAuth tokens. Run `python main.py login` first."
        )
    instance_url = tokens["instance_url"]
    resp = requests.post(
        instance_url.rstrip("/") + "/services/oauth2/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
            "client_secret": client_secret,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=DEFAULT_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(
            f"Refresh failed ({resp.status_code}): {resp.text}. "
            f"Run `python main.py login` to re-authorize."
        )
    refreshed = resp.json()
    merged = {**tokens, **refreshed}
    _save_tokens(merged)
    return SalesforceSession(
        access_token=merged["access_token"],
        instance_url=merged["instance_url"],
        api_version=api_version,
    )


def _save_tokens(tokens: dict[str, Any]) -> None:
    TOKEN_CACHE_PATH.write_text(json.dumps(tokens, indent=2))
    try:
        os.chmod(TOKEN_CACHE_PATH, 0o600)
    except OSError:
        pass


def _load_tokens() -> dict[str, Any] | None:
    if not TOKEN_CACHE_PATH.exists():
        return None
    return json.loads(TOKEN_CACHE_PATH.read_text())
