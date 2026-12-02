#!/usr/bin/env python3
"""
Step 2 -- Authenticator Enrollment Policy.

This is the policy that controls which factors a user is *allowed or
required to enroll in* -- distinct from the Authentication Policy (Step 3),
which controls *when* MFA is demanded at sign-in. Both exist and both must
be configured, or enforcement has nothing to enroll users into.

Usage:
    python3 setup_enrollment_policy.py
"""
from __future__ import annotations

from okta_client import OktaClient


def main() -> None:
    client = OktaClient.from_env()

    print("Creating Authenticator Enrollment Policy...")
    policy = client.create_policy(
        "MFA_ENROLL",
        "LAB Enrollment Policy",
        "Okta Verify optional, Email required -- at least one factor enrolled before MFA can be challenged",
    )
    print(f"  policy id: {policy['id']} (status: {policy['status']})")

    client.create_policy_rule(
        policy["id"],
        "Default enrollment rule",
        conditions={"people": {"users": {"include": ["ALL_USERS"]}}},
        actions={
            "enroll": {
                "self": "OPTIONAL",
                "requirements": {"okta_verify": "OPTIONAL", "email": "REQUIRED", "minOptionalFactorsRequired": 1},
            }
        },
    )

    activated = client.activate_policy(policy["id"])
    print(f"  activated -> status: {activated['status']}")
    print("\nRequirement summary:")
    print("  Okta Verify : OPTIONAL")
    print("  Email       : REQUIRED")
    print("  Minimum authenticators required to enroll: 1 (Okta Verify or Email)")


if __name__ == "__main__":
    main()
