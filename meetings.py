"""Operations on Salesforce Event records associated with a Contact.

In Salesforce, calendar meetings are modeled as Event sObjects. A meeting
is associated with a Contact via the Event.WhoId polymorphic relationship.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sf_client import SalesforceSession, create_record, soql, update_record

EVENT_FIELDS = (
    "Id",
    "Subject",
    "StartDateTime",
    "EndDateTime",
    "Location",
    "Description",
    "WhoId",
    "Who.Name",
    "OwnerId",
    "Owner.Name",
)


def _iso_z(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_contacts(
    session: SalesforceSession,
    name_filter: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Find contacts to grab an Id for the meetings commands."""
    where = ""
    if name_filter:
        safe = name_filter.replace("'", r"\'")
        where = f"WHERE Name LIKE '%{safe}%' "
    query = (
        f"SELECT Id, Name, Email FROM Contact {where}"
        f"ORDER BY Name LIMIT {limit}"
    )
    return soql(session, query)


def list_meetings_for_contact(
    session: SalesforceSession, contact_id: str
) -> list[dict[str, Any]]:
    """Return Events whose WhoId points at the given Contact."""
    fields = ", ".join(EVENT_FIELDS)
    query = (
        f"SELECT {fields} FROM Event "
        f"WHERE WhoId = '{contact_id}' "
        f"ORDER BY StartDateTime DESC"
    )
    return soql(session, query)


def create_meeting_for_contact(
    session: SalesforceSession,
    *,
    contact_id: str,
    subject: str,
    start: datetime,
    duration_minutes: int = 30,
    location: str | None = None,
    description: str | None = None,
) -> str:
    """Create an Event linked to the given Contact, return the new Id."""
    end = start + timedelta(minutes=duration_minutes)
    fields: dict[str, Any] = {
        "Subject": subject,
        "StartDateTime": _iso_z(start),
        "EndDateTime": _iso_z(end),
        "WhoId": contact_id,
    }
    if location:
        fields["Location"] = location
    if description:
        fields["Description"] = description
    return create_record(session, "Event", fields)


def update_meeting(
    session: SalesforceSession,
    *,
    event_id: str,
    subject: str | None = None,
    start: datetime | None = None,
    duration_minutes: int | None = None,
    location: str | None = None,
    description: str | None = None,
) -> None:
    """Update one or more fields on an existing Event.

    Only fields explicitly passed are sent to Salesforce. If `start` is
    provided, `EndDateTime` is recomputed from `duration_minutes`
    (defaulting to 30 minutes when not given).
    """
    fields: dict[str, Any] = {}
    if subject is not None:
        fields["Subject"] = subject
    if start is not None:
        duration = duration_minutes if duration_minutes is not None else 30
        fields["StartDateTime"] = _iso_z(start)
        fields["EndDateTime"] = _iso_z(start + timedelta(minutes=duration))
    if location is not None:
        fields["Location"] = location
    if description is not None:
        fields["Description"] = description
    if not fields:
        raise RuntimeError("update_meeting: no fields supplied to update")
    update_record(session, "Event", event_id, fields)
