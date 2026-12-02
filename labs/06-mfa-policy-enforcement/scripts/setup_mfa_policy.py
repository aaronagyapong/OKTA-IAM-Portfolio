#!/usr/bin/env python3
"""
Step 3 -- Authentication (sign-on) Policy requiring MFA, scoped to one app.

Deliberately scoped to a single lab app (LAB-MFA-Test-App) rather than set
org-wide: setting an unscoped policy as the org default takes effect on your
*own* next login too, which is a fast way to lock yourself out of a
Developer/Integrator org with no one else to unlock it. Scoping to one app
first, then promoting to org-default once you've verified enrollment works,
is the safer order of operations -- see the real-org section below.

Usage:
    python3 setup_mfa_policy.py
"""
from __future__ import annotations

from okta_client import OktaClient


def main() -> None:
    client = OktaClient.from_env()

    print("Creating target app 'LAB-MFA-Test-App'...")
    app = client.create_app("LAB-MFA-Test-App")
    print(f"  app id: {app['id']}")

    print("Creating Authentication Policy 'Lab MFA Policy'...")
    policy = client.create_policy("ACCESS_POLICY", "Lab MFA Policy", "Require password + another factor for this app")
    print(f"  policy id: {policy['id']} (status: {policy['status']})")

    client.create_policy_rule(
        policy["id"],
        "Require MFA for All Users",
        conditions={"network": {"connection": "ANYWHERE"}, "people": {"users": {"include": ["ALL_USERS"]}}},
        actions={"appSignOn": {"access": "ALLOW", "verificationMethod": {"factorMode": "2FA", "type": "ASSURANCE"}}},
    )

    activated = client.activate_policy(policy["id"])
    print(f"  activated -> status: {activated['status']}")

    print(f"Assigning policy to app {app['id']}...")
    updated_app = client.assign_policy_to_app(app["id"], policy["id"])
    print(f"  {updated_app['label']} accessPolicyId -> {updated_app['accessPolicyId']}")

    print(f"\nDone. APP_ID={app['id']} -- pass this to simulate_signin.py.")


if __name__ == "__main__":
    main()
