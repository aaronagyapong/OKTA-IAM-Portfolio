"""
Tiny Okta API client shared by every script in this lab.

Works two ways, picked up from environment variables:

  Lab A (mock, risk-free, no Okta account needed):
      OKTA_ORG_URL=http://127.0.0.1:8778
      OKTA_API_TOKEN=lab-mock-token

  Lab B (your real Okta Developer org):
      OKTA_ORG_URL=https://dev-xxxxxxx.okta.com
      OKTA_API_TOKEN=<the SSWS token you created in Security > API > Tokens>

Never hardcode a real token in a file that gets committed. This module only
ever reads it from the environment.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from typing import Any

import requests


class OktaClientError(RuntimeError):
    pass


@dataclass
class OktaClient:
    org_url: str
    token: str
    timeout: int = 15

    @classmethod
    def from_env(cls) -> "OktaClient":
        org_url = os.environ.get("OKTA_ORG_URL", "").rstrip("/")
        token = os.environ.get("OKTA_API_TOKEN", "")
        if not org_url or not token:
            sys.exit(
                "Set OKTA_ORG_URL and OKTA_API_TOKEN first.\n"
                "  Lab A (mock):  export OKTA_ORG_URL=http://127.0.0.1:8778 ; export OKTA_API_TOKEN=lab-mock-token\n"
                "  Lab B (real):  export OKTA_ORG_URL=https://<your-org>.okta.com ; export OKTA_API_TOKEN=<token>"
            )
        return cls(org_url=org_url, token=token)

    @property
    def _headers(self) -> dict:
        return {
            "Authorization": f"SSWS {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def request(self, method: str, path: str, **kwargs) -> Any:
        url = f"{self.org_url}{path}"
        for attempt in range(4):
            resp = requests.request(
                method, url, headers=self._headers, timeout=self.timeout, **kwargs
            )
            if resp.status_code == 429:
                reset = resp.headers.get("X-Rate-Limit-Reset")
                wait = 2 ** attempt
                if reset:
                    try:
                        wait = max(1, int(reset) - int(time.time()))
                    except ValueError:
                        pass
                print(f"  rate limited, waiting {wait}s...", file=sys.stderr)
                time.sleep(min(wait, 30))
                continue
            if resp.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                raise OktaClientError(f"{method} {path} -> {resp.status_code}: {resp.text}")
            return resp.json() if resp.text else None
        raise OktaClientError(f"{method} {path} failed after retries")

    # --- Users -----------------------------------------------------------
    def get_user(self, user_id: str) -> dict:
        return self.request("GET", f"/api/v1/users/{user_id}")

    def create_user(self, profile: dict, activate: bool = False) -> dict:
        return self.request(
            "POST",
            f"/api/v1/users?activate={'true' if activate else 'false'}",
            json={"profile": profile},
        )

    def suspend_user(self, user_id: str) -> None:
        self.request("POST", f"/api/v1/users/{user_id}/lifecycle/suspend")

    def unsuspend_user(self, user_id: str) -> None:
        self.request("POST", f"/api/v1/users/{user_id}/lifecycle/unsuspend")

    def deactivate_user(self, user_id: str, send_email: bool = False) -> None:
        self.request(
            "POST",
            f"/api/v1/users/{user_id}/lifecycle/deactivate?sendEmail={'true' if send_email else 'false'}",
        )

    def delete_user(self, user_id: str) -> None:
        self.request("DELETE", f"/api/v1/users/{user_id}")

    # --- Groups ------------------------------------------------------------
    def create_group(self, name: str, description: str = "") -> dict:
        return self.request(
            "POST",
            "/api/v1/groups",
            json={"profile": {"name": name, "description": description}},
        )

    def create_group_rule(self, name: str, group_id: str, expression: str) -> dict:
        body = {
            "type": "group_rule",
            "name": name,
            "conditions": {
                "expression": {"type": "urn:okta:expression:1.0", "value": expression}
            },
            "actions": {"assignUserToGroups": {"groupIds": [group_id]}},
        }
        return self.request("POST", "/api/v1/groups/rules", json=body)

    def activate_group_rule(self, rule_id: str) -> dict:
        return self.request("POST", f"/api/v1/groups/rules/{rule_id}/lifecycle/activate")

    # --- App provisioning connection (SCIM push target) --------------------
    def set_provisioning_connection(self, app_id: str, base_url: str, auth_scheme: str, token: str) -> dict:
        body = {
            "profile": {"authScheme": auth_scheme, "token": token, "baseUrl": base_url},
        }
        return self.request(
            "POST", f"/api/v1/apps/{app_id}/connections/default", json=body
        )
