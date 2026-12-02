# Okta IAM Portfolio

Six hands-on Okta labs covering SSO, access governance, lifecycle automation, MFA enforcement, and admin tooling — each with working code or a reproducible console walkthrough, not just screenshots of a finished state.

Every lab runs against a free Okta Integrator org or a local mock with no paid tenant required, and says plainly where it's simulating something (a local mock standing in for a real org) versus where it's real, working code end to end.

## Labs

| # | Lab | What it demonstrates |
|---|---|---|
| 01 | [SAML 2.0 SSO](labs/01-saml-sso/) | Configure Okta as a SAML 2.0 IdP for a test Service Provider: attribute mapping, signed assertions, end-to-end federation verification |
| 02 | [Group Access Management](labs/02-group-access/) | Group-based app assignment instead of per-user access, plus delegated admin rights scoped to a group via a constrained admin role |
| 03 | [User Lifecycle Management](labs/03-user-lifecycle/) | Onboarding, profile/custom-attribute management, credential resets, and the active → suspended → deactivated status lifecycle with System Log audit verification |
| 04 | [Lifecycle & Provisioning Automation](labs/04-lifecycle-provisioning/) | Dynamic group rules (attribute-based entitlement), SCIM 2.0 provisioning to a real downstream app, and the suspend/deactivate/delete state machine — fully scripted in Python against a local mock or a real org |
| 05 | [PowerShell + Python Admin Toolkit](labs/05-powershell-automation/) | Bulk profile updates, stale-account detection, group/rule auditing, and SSWS/OAuth credential rotation — a reusable PowerShell module with pagination, rate-limit backoff, and host-pinning, backed by a dependency-free local mock + self-test |
| 06 | [Authenticators & MFA Policy Enforcement](labs/06-mfa-policy-enforcement/) | Authenticator activation (Okta Verify, Email), the Authenticator Enrollment Policy vs. Authentication Policy distinction, app-scoped MFA enforcement, and sign-in testing against this portfolio's own existing seeded users — fully scripted in Python against a local mock or a real org |

Each lab folder is self-contained: open its `README.md` for the full walkthrough (architecture, prerequisites, step-by-step with screenshots or captured output, skills demonstrated).

## Skills across the portfolio

- **Protocols & standards:** SAML 2.0, SCIM 2.0 (RFC 7643/7644), OAuth 2.0 (`private_key_jwt`)
- **MFA & authentication policy:** authenticator lifecycle (Okta Verify, Email), Authenticator Enrollment Policies, app-scoped Authentication (sign-on) Policies requiring a second factor
- **Identity lifecycle:** Joiner-Mover-Leaver, group-rule-driven entitlement, the Okta staged/active/suspended/deactivated/deleted state machine and its guardrails
- **Access governance:** group-based access control, delegated/scoped admin roles, least-privilege role constraints
- **Automation & tooling:** PowerShell 7 + Python API clients with auth, pagination, 429/5xx backoff, and credential-host pinning; dependency-free mocks and self-tests so every lab runs with no live tenant required
- **Security hygiene:** environment-based secrets (nothing committed), `-WhatIf` dry runs and change guardrails on anything destructive, redacted screenshots

## Running the labs

Labs 01–03 are console walkthroughs against a free [Okta Integrator Free Plan](https://developer.okta.com/signup/) org — follow the steps in each README directly in the Okta Admin Console.

Labs 04–06 are code-first and runnable locally with no Okta account:

```bash
# Lab 04 - lifecycle & provisioning (Python)
cd labs/04-lifecycle-provisioning
pip install -r requirements.txt
./run_lab_a.sh

# Lab 05 - PowerShell + Python admin toolkit
cd labs/05-powershell-automation
python3 lab/mock_okta.py &
pwsh

# Lab 06 - authenticators & MFA policy enforcement (Python)
cd labs/06-mfa-policy-enforcement
pip install -r requirements.txt
./run_lab_a.sh
```

See each lab's README for full prerequisites and the real-org (Lab B) path.

## About this repo

Built and maintained by [Aaron Agyapong](https://github.com/aaronagyapong), IAM analyst/engineer. Everything here runs against my own free-tier Okta org or a local mock — no production data, no real org identifiers beyond a disposable free-tier tenant.
