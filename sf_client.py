"""Salesforce REST client + OAuth helpers.

Supports two auth methods, selected by the SF_AUTH_METHOD env var:

  - 'client_credentials' (default) — customer-side ECA, server-to-server,
    runs as a designated Run As user. See `authenticate_client_credentials`.
  - 'web_server' — service-provider-side ECA, customer authorizes via the
    browser. Runs as the authorizing user. See `auth_oauth.py`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests

DEFAULT_API_VERSION = "v60.0"
DEFAULT_TIMEOUT = 30


@dataclass
class SalesforceSession:
    access_token: str
    instance_url: str
    api_version: str = DEFAULT_API_VERSION

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def url(self, path: str) -> str:
        return f"{self.instance_url}/services/data/{self.api_version}{path}"


def authenticate_client_credentials(
    *,
    login_url: str,
    client_id: str,
    client_secret: str,
    api_version: str = DEFAULT_API_VERSION,
) -> SalesforceSession:
    """Exchange Consumer Key + Secret for an access token (Client Credentials)."""
    token_url = login_url.rstrip("/") + "/services/oauth2/token"
    resp = requests.post(
        token_url,
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=DEFAULT_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(
            f"Salesforce auth failed ({resp.status_code}): {resp.text}"
        )
    body = resp.json()
    return SalesforceSession(
        access_token=body["access_token"],
        instance_url=body["instance_url"],
        api_version=api_version,
    )


def authenticate_from_env() -> SalesforceSession:
    """Dispatch to the right auth flow based on SF_AUTH_METHOD."""
    method = os.environ.get("SF_AUTH_METHOD", "client_credentials").strip().lower()
    api_version = os.environ.get("SF_API_VERSION", DEFAULT_API_VERSION)

    if method in ("client_credentials", "client-credentials", "cc"):
        return _from_env_client_credentials(api_version)
    if method in ("web_server", "web-server", "oauth", "authorization_code"):
        return _from_env_web_server(api_version)
    raise RuntimeError(
        f"Unknown SF_AUTH_METHOD: {method!r}. "
        f"Expected 'client_credentials' or 'web_server'."
    )


def _from_env_client_credentials(api_version: str) -> SalesforceSession:
    required = ("SF_LOGIN_URL", "SF_CLIENT_ID", "SF_CLIENT_SECRET")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            "SF_AUTH_METHOD=client_credentials but missing: " + ", ".join(missing)
        )
    return authenticate_client_credentials(
        login_url=os.environ["SF_LOGIN_URL"],
        client_id=os.environ["SF_CLIENT_ID"],
        client_secret=os.environ["SF_CLIENT_SECRET"],
        api_version=api_version,
    )


def _from_env_web_server(api_version: str) -> SalesforceSession:
    # Local import to avoid an import cycle (auth_oauth imports from sf_client).
    from auth_oauth import authenticate_with_cached_refresh_token

    required = ("SF_VENDOR_CLIENT_ID", "SF_VENDOR_CLIENT_SECRET")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            "SF_AUTH_METHOD=web_server but missing: " + ", ".join(missing)
        )
    return authenticate_with_cached_refresh_token(
        client_id=os.environ["SF_VENDOR_CLIENT_ID"],
        client_secret=os.environ["SF_VENDOR_CLIENT_SECRET"],
        api_version=api_version,
    )


def soql(session: SalesforceSession, query: str) -> list[dict[str, Any]]:
    """Run a SOQL query, transparently paging through large result sets."""
    records: list[dict[str, Any]] = []
    url = session.url(f"/query?q={quote(query)}")
    while True:
        resp = requests.get(url, headers=session.headers, timeout=DEFAULT_TIMEOUT)
        if not resp.ok:
            raise RuntimeError(
                f"SOQL query failed ({resp.status_code}): {resp.text}"
            )
        body = resp.json()
        records.extend(body.get("records", []))
        next_path = body.get("nextRecordsUrl")
        if body.get("done", True) or not next_path:
            break
        url = f"{session.instance_url}{next_path}"
    return records


def create_record(
    session: SalesforceSession, sobject: str, fields: dict[str, Any]
) -> str:
    """Create an sObject and return its Id."""
    resp = requests.post(
        session.url(f"/sobjects/{sobject}/"),
        json=fields,
        headers=session.headers,
        timeout=DEFAULT_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(
            f"Create {sobject} failed ({resp.status_code}): {resp.text}"
        )
    return resp.json()["id"]


def update_record(
    session: SalesforceSession,
    sobject: str,
    record_id: str,
    fields: dict[str, Any],
) -> None:
    """Update an sObject via PATCH. Returns nothing on success (HTTP 204)."""
    resp = requests.patch(
        session.url(f"/sobjects/{sobject}/{record_id}"),
        json=fields,
        headers=session.headers,
        timeout=DEFAULT_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(
            f"Update {sobject} {record_id} failed ({resp.status_code}): {resp.text}"
        )
