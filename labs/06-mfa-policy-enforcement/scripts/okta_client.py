"""
Tiny Okta API client shared by every script in this lab.

Works two ways, picked up from environment variables:

  Lab A (mock, risk-free, no Okta account needed):
      OKTA_ORG_URL=http://127.0.0.1:8780
      OKTA_API_TOKEN=lab-mock-token

  Lab B (your real Okta org):
      OKTA_ORG_URL=https://integrator-5832766.okta.com
      OKTA_API_TOKEN=<the SSWS token you created in Security > API > Tokens>

Never hardcode a real token in a file that gets committed. This module only
ever reads it from the environment -- same pattern as the lifecycle &
provisioning lab's okta_client.py.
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
                "  Lab A (mock):  export OKTA_ORG_URL=http://127.0.0.1:8780 ; export OKTA_API_TOKEN=lab-mock-token\n"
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
            resp = requests.request(method, url, headers=self._headers, timeout=self.timeout, **kwargs)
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

    # --- Users --------------------------------------------------------
    def find_user_by_email(self, email: str) -> dict | None:
        results = self.request("GET", f'/api/v1/users?search=profile.email eq "{email}"')
        return results[0] if results else None

    # --- Authenticators -------------------------------------------------
    def list_authenticators(self) -> list[dict]:
        return self.request("GET", "/api/v1/authenticators")

    def activate_authenticator(self, authenticator_id: str, methods: list[str] | None = None) -> dict:
        return self.request(
            "POST",
            f"/api/v1/authenticators/{authenticator_id}/lifecycle/activate",
            json={"methods": methods or []},
        )

    # --- Policies ---------------------------------------------------------
    def create_policy(self, policy_type: str, name: str, description: str = "") -> dict:
        return self.request(
            "POST", "/api/v1/policies", json={"type": policy_type, "name": name, "description": description}
        )

    def create_policy_rule(self, policy_id: str, name: str, conditions: dict, actions: dict) -> dict:
        return self.request(
            "POST", f"/api/v1/policies/{policy_id}/rules", json={"name": name, "conditions": conditions, "actions": actions}
        )

    def activate_policy(self, policy_id: str) -> dict:
        return self.request("POST", f"/api/v1/policies/{policy_id}/lifecycle/activate")

    # --- Apps -------------------------------------------------------------
    def create_app(self, label: str) -> dict:
        return self.request("POST", "/api/v1/apps", json={"label": label})

    def assign_policy_to_app(self, app_id: str, policy_id: str) -> dict:
        return self.request("PUT", f"/api/v1/apps/{app_id}/policies/{policy_id}")

    # --- Lab-only sign-in simulator (mock only -- see README) --------------
    def simulate_signin(self, email: str, app_id: str, factor_verified: bool) -> tuple[int, dict]:
        url = f"{self.org_url}/_lab/signin"
        resp = requests.post(
            url, headers=self._headers, json={"email": email, "appId": app_id, "factorVerified": factor_verified}, timeout=self.timeout
        )
        return resp.status_code, (resp.json() if resp.text else {})
