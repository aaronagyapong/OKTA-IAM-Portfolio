#!/usr/bin/env python3
"""
Lab B only: wire a real Okta app's SCIM provisioning connection at a
downstream base URL, via the Provisioning Connections API.

This is the API-driven alternative to the manual console path
(Applications > [app] > Provisioning > Integration > Edit), useful once
you already have a SCIM-capable app in Okta (e.g. installed from the OIN
catalog as "SCIM 2.0 Test App (OAuth Bearer Token)") and just need to
point it at a reachable SCIM base URL + bearer token.

Usage:
    export OKTA_ORG_URL=https://dev-xxxxxxx.okta.com
    export OKTA_API_TOKEN=<your SSWS token>
    python3 create_scim_app_connection.py --app-id 0oaXXXXXXXXXXXX \
        --base-url https://<your-tunnel>.ngrok-free.app/scim/v2 \
        --token lab-scim-secret
"""
from __future__ import annotations

import argparse

from okta_client import OktaClient, OktaClientError


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-id", required=True, help="Okta app instance ID (from the app's URL in Admin Console)")
    parser.add_argument("--base-url", required=True, help="Publicly reachable base URL of scim-app/scim_server.py, e.g. https://xxxx.ngrok-free.app/scim/v2")
    parser.add_argument("--token", required=True, help="Bearer token the SCIM app expects (SCIM_BEARER_TOKEN)")
    args = parser.parse_args()

    client = OktaClient.from_env()
    try:
        result = client.set_provisioning_connection(
            args.app_id, args.base_url, auth_scheme="TOKEN", token=args.token
        )
    except OktaClientError as exc:
        raise SystemExit(
            f"Could not set the provisioning connection: {exc}\n"
            "Common cause: the app wasn't created with a SCIM-capable integration "
            "(install 'SCIM 2.0 Test App (OAuth Bearer Token)' from the OIN catalog first)."
        )
    print("Provisioning connection set:")
    print(result)
    print(
        "\nNext: Admin Console -> Applications -> [app] -> Provisioning -> To App, "
        "enable Create/Update/Deactivate, then assign a user to the app to see it "
        "provisioned into scim-app/scim_server.py."
    )


if __name__ == "__main__":
    main()
