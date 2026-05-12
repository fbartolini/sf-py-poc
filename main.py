"""CLI demo for the Salesforce meetings PoC.

Subcommands:
    contacts        - search Contact records (helper to grab an Id)
    list-meetings   - list Event records associated with a Contact
    create-meeting  - create an Event associated with a Contact
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

from dotenv import load_dotenv

from auth_oauth import login_and_cache_tokens
from meetings import (
    create_meeting_for_contact,
    find_contacts,
    list_meetings_for_contact,
    update_meeting,
)
from seed import (
    DEFAULT_ACCOUNT_NAME,
    DEFAULT_CONTACT_EMAIL,
    DEFAULT_CONTACT_LAST_NAME,
    create_demo_account_and_contact,
)
from sf_client import authenticate_from_env


def _dump(records) -> None:
    print(json.dumps(records, indent=2, default=str))


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def cmd_login(args: argparse.Namespace) -> None:
    required = ("SF_LOGIN_URL", "SF_VENDOR_CLIENT_ID", "SF_VENDOR_CLIENT_SECRET")
    missing = [n for n in required if not os.environ.get(n)]
    if missing:
        raise RuntimeError(
            "Missing required environment variables for OAuth login: "
            + ", ".join(missing)
        )
    tokens = login_and_cache_tokens(
        login_url=os.environ["SF_LOGIN_URL"],
        client_id=os.environ["SF_VENDOR_CLIENT_ID"],
        client_secret=os.environ["SF_VENDOR_CLIENT_SECRET"],
    )
    print("Authorized. Tokens cached to ./tokens.json.")
    print(f"  instance_url: {tokens['instance_url']}")
    print("Set SF_AUTH_METHOD=web_server in your .env to use this session.")


def cmd_contacts(args: argparse.Namespace) -> None:
    session = authenticate_from_env()
    _dump(find_contacts(session, name_filter=args.query, limit=args.limit))


def cmd_setup_demo_data(args: argparse.Namespace) -> None:
    session = authenticate_from_env()
    result = create_demo_account_and_contact(
        session,
        account_name=args.account_name,
        contact_first_name=args.first_name,
        contact_last_name=args.last_name,
        contact_email=args.email,
    )
    print(f"Created Account {result.account_id}")
    print(f"Created Contact {result.contact_id}")
    print()
    print("Next, create a meeting against the new Contact, e.g.:")
    print(
        f"  python main.py create-meeting --contact-id {result.contact_id} "
        f'--subject "Demo meeting" --start "2026-06-15T14:00:00Z"'
    )


def cmd_list_meetings(args: argparse.Namespace) -> None:
    session = authenticate_from_env()
    _dump(list_meetings_for_contact(session, args.contact_id))


def cmd_create_meeting(args: argparse.Namespace) -> None:
    session = authenticate_from_env()
    new_id = create_meeting_for_contact(
        session,
        contact_id=args.contact_id,
        subject=args.subject,
        start=_parse_iso(args.start),
        duration_minutes=args.duration,
        location=args.location,
        description=args.description,
    )
    print(f"Created Event {new_id}")


def cmd_update_meeting(args: argparse.Namespace) -> None:
    session = authenticate_from_env()
    update_meeting(
        session,
        event_id=args.event_id,
        subject=args.subject,
        start=_parse_iso(args.start) if args.start else None,
        duration_minutes=args.duration,
        location=args.location,
        description=args.description,
    )
    print(f"Updated Event {args.event_id}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Salesforce meetings PoC")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_login = sub.add_parser(
        "login",
        help="OAuth Web Server Flow — authorize the vendor app to access your org",
    )
    p_login.set_defaults(func=cmd_login)

    p_contacts = sub.add_parser("contacts", help="Search Contact records")
    p_contacts.add_argument("--query", help="Filter on Contact.Name LIKE")
    p_contacts.add_argument("--limit", type=int, default=20)
    p_contacts.set_defaults(func=cmd_contacts)

    p_seed = sub.add_parser(
        "setup-demo-data",
        help="Create a sample Account and Contact for the demo",
    )
    p_seed.add_argument("--account-name", default=DEFAULT_ACCOUNT_NAME)
    p_seed.add_argument("--first-name", help="Contact FirstName (optional)")
    p_seed.add_argument("--last-name", default=DEFAULT_CONTACT_LAST_NAME)
    p_seed.add_argument("--email", default=DEFAULT_CONTACT_EMAIL)
    p_seed.set_defaults(func=cmd_setup_demo_data)

    p_list = sub.add_parser(
        "list-meetings", help="List meetings (Events) for a Contact"
    )
    p_list.add_argument("--contact-id", required=True)
    p_list.set_defaults(func=cmd_list_meetings)

    p_create = sub.add_parser(
        "create-meeting", help="Create a meeting (Event) for a Contact"
    )
    p_create.add_argument("--contact-id", required=True)
    p_create.add_argument("--subject", required=True)
    p_create.add_argument(
        "--start",
        required=True,
        help="ISO 8601 start time, e.g. 2026-06-15T14:00:00Z",
    )
    p_create.add_argument(
        "--duration", type=int, default=30, help="Duration in minutes (default 30)"
    )
    p_create.add_argument("--location")
    p_create.add_argument("--description")
    p_create.set_defaults(func=cmd_create_meeting)

    p_update = sub.add_parser(
        "update-meeting", help="Update an existing meeting (Event) by Id"
    )
    p_update.add_argument(
        "--event-id", required=True, help="Salesforce Event Id (starts with 00U)"
    )
    p_update.add_argument("--subject")
    p_update.add_argument(
        "--start",
        help="ISO 8601 start time. EndDateTime is recomputed from --duration.",
    )
    p_update.add_argument(
        "--duration",
        type=int,
        help="Minutes; only used when --start is also provided (default 30).",
    )
    p_update.add_argument("--location")
    p_update.add_argument("--description")
    p_update.set_defaults(func=cmd_update_meeting)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
