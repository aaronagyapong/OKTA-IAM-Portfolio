#!/usr/bin/env python3
"""
Step 4 -- test enforcement against one of this account's real seeded users.

There's no public Okta API to "attempt a sign-in" on demand -- real
authentication happens interactively against Okta's hosted sign-in page, the
same way Lab 4 of the training guide this lab is based on has you test it by
hand in an incognito window. This script's --factor-verified flag plays that
part against the mock so the policy decision (and the resulting System
Log-style event) is visible without a browser. Against a real org, skip this
script and just sign in as the user in an incognito window instead.

Usage:
    python3 simulate_signin.py --email JasonStewart@outlook.com --app-id 0oa000001
    python3 simulate_signin.py --email JasonStewart@outlook.com --app-id 0oa000001 --factor-verified
"""
from __future__ import annotations

import argparse
import json

from okta_client import OktaClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True, help="one of this account's seeded users, e.g. JasonStewart@outlook.com")
    parser.add_argument("--app-id", required=True, help="app id printed by setup_mfa_policy.py")
    parser.add_argument("--factor-verified", action="store_true", help="simulate the user approving the Okta Verify push")
    args = parser.parse_args()

    client = OktaClient.from_env()

    print(f"Attempting sign-in as {args.email} -> app {args.app_id} (factor_verified={args.factor_verified})")
    status, body = client.simulate_signin(args.email, args.app_id, args.factor_verified)
    print(f"  HTTP {status}")
    print(" ", json.dumps(body, indent=2).replace("\n", "\n  "))

    if status == 401:
        print("\nPassword accepted, but the policy requires a second factor -- exactly what Step 3's")
        print("rule enforces. Re-run with --factor-verified to simulate approving the Okta Verify push.")
    elif status == 200 and body.get("mfaRequired"):
        print("\nSession granted after password + factor. This is the mfa.challenge.verify event")
        print("the training guide's Lab 4 checkpoint asks you to confirm in the System Log.")


if __name__ == "__main__":
    main()
