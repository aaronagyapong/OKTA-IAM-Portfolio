#!/usr/bin/env python3
"""
Step 1 -- enable the authenticators this lab's policies will require.

A fresh org only has Password active. Okta Verify and Email Authentication
exist as authenticator *types* but stay INACTIVE until an admin turns them
on -- this script does that and enables the specific methods (push + TOTP
for Okta Verify) this lab's enrollment policy expects in Step 2.

Usage:
    python3 configure_authenticators.py
"""
from __future__ import annotations

from okta_client import OktaClient


def main() -> None:
    client = OktaClient.from_env()

    print("Authenticators before:")
    for a in client.list_authenticators():
        print(f"  {a['name']:<22} status={a['status']}")

    print("\nActivating Okta Verify (push + TOTP)...")
    ov = client.activate_authenticator("aut2ov", methods=["push", "totp"])
    print(f"  {ov['name']} -> {ov['status']} (methods: {ov['settings']['allowedFor']})")

    print("Activating Email Authentication...")
    email = client.activate_authenticator("aut3email", methods=["email_otp"])
    print(f"  {email['name']} -> {email['status']} (methods: {email['settings']['allowedFor']})")

    print("\nAuthenticators after:")
    for a in client.list_authenticators():
        print(f"  {a['name']:<22} status={a['status']}")


if __name__ == "__main__":
    main()
