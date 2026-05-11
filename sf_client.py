"""Salesforce REST client using the OAuth 2.0 Client Credentials flow.

Designed for server-to-server integrations driven by a Salesforce
External Client App that has Client Credentials Flow enabled.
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


def authenticate(
    *,
    login_url: str,
    client_id: str,
    client_secret: str,
    api_version: str = DEFAULT_API_VERSION,
) -> SalesforceSession:
    """Exchange Consumer Key + Secret for an access token."""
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
    """Build a session from SF_LOGIN_URL / SF_CLIENT_ID / SF_CLIENT_SECRET."""
    required = ("SF_LOGIN_URL", "SF_CLIENT_ID", "SF_CLIENT_SECRET")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            "Missing required environment variables: " + ", ".join(missing)
        )
    return authenticate(
        login_url=os.environ["SF_LOGIN_URL"],
        client_id=os.environ["SF_CLIENT_ID"],
        client_secret=os.environ["SF_CLIENT_SECRET"],
        api_version=os.environ.get("SF_API_VERSION", DEFAULT_API_VERSION),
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
