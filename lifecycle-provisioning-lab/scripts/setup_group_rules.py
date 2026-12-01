#!/usr/bin/env python3
"""
Dynamic entitlement assignment via Okta group rules.

Creates a target group, a rule that auto-assigns users into it based on a
profile attribute, activates the rule, and reports who it caught -- the
pattern behind "give every Engineering hire the Engineering-Apps group
with no manual assignment."

Usage:
    python3 setup_group_rules.py --department Engineering --group "LAB-Engineering-Apps"
"""
from __future__ import annotations

import argparse
import json
import sys

from okta_client import OktaClient, OktaClientError


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--department", default="Engineering", help="profile.department value to match")
    parser.add_argument("--group", default="LAB-Engineering-Apps", help="name of the group to dynamically populate")
    args = parser.parse_args()

    client = OktaClient.from_env()

    print(f"Creating target group '{args.group}'...")
    group = client.create_group(
        args.group, description=f"Auto-populated: profile.department == {args.department}"
    )
    print(f"  group id: {group['id']}")

    expression = f'user.profile.department=="{args.department}"'
    rule_name = f"LAB rule: department={args.department}"
    print(f"Creating group rule: {rule_name}")
    rule = client.create_group_rule(rule_name, group["id"], expression)
    print(f"  rule id: {rule['id']} (status: {rule['status']})")

    print("Activating rule (this is when Okta evaluates existing users)...")
    try:
        result = client.activate_group_rule(rule["id"])
    except OktaClientError as exc:
        print(f"Could not activate rule: {exc}", file=sys.stderr)
        sys.exit(1)

    print(json.dumps(result, indent=2))
    print(
        "\nDone. New users created with matching "
        f"profile.department=='{args.department}' will land in '{args.group}' "
        "automatically -- no manual group assignment step."
    )


if __name__ == "__main__":
    main()
