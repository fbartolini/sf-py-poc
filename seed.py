"""Create demo Account + Contact records to drive the meetings PoC.

The records use recognizable default names so they're easy to find (and
delete) in the Salesforce UI after demos.
"""
from __future__ import annotations

from typing import NamedTuple

from sf_client import SalesforceSession, create_record

DEFAULT_ACCOUNT_NAME = "Meetings PoC Demo Account"
DEFAULT_CONTACT_LAST_NAME = "Demo Contact"
DEFAULT_CONTACT_EMAIL = "demo@meetings-poc.example"


class DemoData(NamedTuple):
    account_id: str
    contact_id: str


def create_demo_account_and_contact(
    session: SalesforceSession,
    *,
    account_name: str = DEFAULT_ACCOUNT_NAME,
    contact_first_name: str | None = None,
    contact_last_name: str = DEFAULT_CONTACT_LAST_NAME,
    contact_email: str = DEFAULT_CONTACT_EMAIL,
) -> DemoData:
    """Create an Account and a Contact linked to it. Returns both Ids."""
    account_id = create_record(session, "Account", {"Name": account_name})
    contact_fields: dict[str, str] = {
        "LastName": contact_last_name,
        "AccountId": account_id,
        "Email": contact_email,
    }
    if contact_first_name:
        contact_fields["FirstName"] = contact_first_name
    contact_id = create_record(session, "Contact", contact_fields)
    return DemoData(account_id=account_id, contact_id=contact_id)
