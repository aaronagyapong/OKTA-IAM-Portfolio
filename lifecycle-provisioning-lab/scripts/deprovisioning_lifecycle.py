#!/usr/bin/env python3
"""
Walks a user through Okta's real lifecycle states and shows what each one
actually means -- and proves the guardrails that make the difference matter:

  ACTIVE -> SUSPENDED   : reversible, temporary, sessions killed, app access
                           blocked, but the account and its data/assignments
                           are untouched and billable in most app pricing.
                           Typical use: leave of absence, security hold.

  SUSPENDED -> ACTIVE    : unsuspend. The only way back from SUSPENDED.

  ACTIVE -> DEACTIVATED  : harder stop. All app assignments and sessions are
                           revoked; group memberships are dropped; the
                           profile is kept (for audit) but the user cannot
                           sign in and must be fully re-provisioned to
                           return. Typical use: termination, offboarding.

  DEACTIVATED -> DELETED : permanent. Okta will refuse to delete a user
                           that isn't DEACTIVATED first -- this script
                           demonstrates that refusal on purpose before
                           doing it the right way.

Usage:
    python3 deprovisioning_lifecycle.py --first Jane --last Doe --department Finance
"""
from __future__ import annotations

import argparse
import sys

from okta_client import OktaClient, OktaClientError


def step(label: str) -> None:
    print(f"\n--- {label} ---")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", default="Lab")
    parser.add_argument("--last", default="Leaver")
    parser.add_argument("--department", default="Finance")
    args = parser.parse_args()

    client = OktaClient.from_env()
    email = f"{args.first.lower()}.{args.last.lower()}@lab.local"

    step("Create user (STAGED)")
    user = client.create_user(
        {
            "firstName": args.first,
            "lastName": args.last,
            "email": email,
            "login": email,
            "department": args.department,
        },
        activate=True,
    )
    uid = user["id"]
    print(f"user {uid} status={user['status']}")

    step("Attempt to DELETE an ACTIVE user (should be refused)")
    try:
        client.delete_user(uid)
        print("UNEXPECTED: delete succeeded without deactivation first")
    except OktaClientError as exc:
        print(f"Refused as expected: {exc}")

    step("SUSPEND (reversible hold, e.g. leave of absence)")
    client.suspend_user(uid)
    print(f"user {uid} is now SUSPENDED -- sign-in blocked, nothing else changed")

    step("UNSUSPEND (back to work)")
    client.unsuspend_user(uid)
    print(f"user {uid} is back to ACTIVE")

    step("DEACTIVATE (offboarding -- revokes app access & group membership)")
    client.deactivate_user(uid)
    print(f"user {uid} is now DEACTIVATED -- profile kept for audit, everything else revoked")

    step("DELETE (now allowed -- permanent, no undo)")
    client.delete_user(uid)
    print(f"user {uid} permanently removed")

    step("Confirm it's really gone")
    try:
        client.get_user(uid)
        print("UNEXPECTED: user still readable after delete")
        sys.exit(1)
    except OktaClientError:
        print("Confirmed: GET now 404s. Lifecycle demo complete.")


if __name__ == "__main__":
    main()
