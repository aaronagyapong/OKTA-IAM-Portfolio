#!/usr/bin/env python3
"""
SCIM provisioning to a downstream app -- demonstrated end to end.

In a real org, once you configure a SCIM app's Provisioning connection in
the Admin Console (or via okta_client.set_provisioning_connection below),
Okta's own provisioning engine makes these exact calls to the app whenever
a user is assigned, updated, or unassigned. There is no public API to
*trigger* that engine on demand -- it fires on assignment events inside
Okta -- so this script plays Okta's part against the SCIM app in
scim-app/scim_server.py, using the real SCIM 2.0 wire format, so you can
see and verify every call that would otherwise happen invisibly.

Flow demonstrated:
  1. Create a user in Okta (mock or real)            -> okta_client
  2. Provision that same user into the SCIM app       -> POST /scim/v2/Users
  3. Deactivate the user in Okta                       -> okta_client
  4. Reflect that as a PATCH {"active": false}         -> PATCH /scim/v2/Users/{id}
     (this is the actual request Okta's SCIM connector sends on deactivate)

Usage:
    # terminal 1
    python3 ../mock/mock_okta.py
    # terminal 2
    export SCIM_BEARER_TOKEN=lab-scim-secret
    python3 ../scim-app/scim_server.py
    # terminal 3
    export OKTA_ORG_URL=http://127.0.0.1:8778
    export OKTA_API_TOKEN=lab-mock-token
    export SCIM_APP_URL=http://127.0.0.1:8779/scim/v2
    export SCIM_BEARER_TOKEN=lab-scim-secret
    python3 scim_push_demo.py
"""
from __future__ import annotations

import os
import sys

import requests
from okta_client import OktaClient


def scim_headers() -> dict:
    token = os.environ.get("SCIM_BEARER_TOKEN", "lab-scim-secret")
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/scim+json",
    }


def main() -> None:
    scim_app_url = os.environ.get("SCIM_APP_URL", "http://127.0.0.1:8779/scim/v2")
    okta = OktaClient.from_env()

    print("--- 1. Create user in Okta ---")
    user = okta.create_user(
        {
            "firstName": "Priya",
            "lastName": "Shah",
            "email": "priya.shah@lab.local",
            "login": "priya.shah@lab.local",
            "department": "Engineering",
        },
        activate=True,
    )
    print(f"okta user id: {user['id']} status: {user['status']}")

    print("\n--- 2. Provision into the downstream SCIM app ---")
    scim_body = {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "userName": user["profile"]["email"],
        "name": {
            "givenName": user["profile"]["firstName"],
            "familyName": user["profile"]["lastName"],
        },
        "emails": [{"value": user["profile"]["email"], "primary": True}],
        "active": True,
    }
    resp = requests.post(f"{scim_app_url}/Users", json=scim_body, headers=scim_headers(), timeout=10)
    if resp.status_code not in (200, 201):
        sys.exit(f"SCIM provisioning failed: {resp.status_code} {resp.text}")
    scim_user = resp.json()
    print(f"SCIM app user id: {scim_user['id']}")
    print(f"  {resp.request.method} {resp.request.url}")

    print("\n--- 3. Deactivate in Okta (the JML 'leaver' trigger) ---")
    okta.deactivate_user(user["id"])
    print(f"okta user {user['id']} is now DEACTIVATED")

    print("\n--- 4. Reflect deactivation to the downstream app via SCIM PATCH ---")
    patch_body = {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{"op": "replace", "value": {"active": False}}],
    }
    resp = requests.patch(
        f"{scim_app_url}/Users/{scim_user['id']}", json=patch_body, headers=scim_headers(), timeout=10
    )
    print(f"  {resp.request.method} {resp.request.url} -> {resp.status_code}")
    print(resp.json())

    print(
        "\nDone. The downstream app now shows active=false for this user, "
        "fully in sync with Okta, with no manual step in the target app."
    )


if __name__ == "__main__":
    main()
