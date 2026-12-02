# Okta Authenticators & MFA Policy Enforcement

Turn on Okta's MFA authenticators, configure the two policies that actually enforce multi-factor sign-in (Authenticator Enrollment Policy and Authentication Policy), scope enforcement to one app instead of the whole org, and prove the enforcement decision end to end — against this account's own existing users, not throwaway placeholder accounts.

| | |
|---|---|
| **Pattern** | Authenticator activation + Authenticator Enrollment Policy + Authentication (sign-on) Policy, app-scoped |
| **Identity source** | Okta Integrator Free Plan (`integrator-5832766.okta.com`) |
| **Time to complete** | ~10 minutes (Lab A, local) / ~15 minutes (Lab B, real org) |
| **Difficulty** | Intermediate |
| **Cost** | Free |

---

## Table of contents

1. [What you will learn](#what-you-will-learn)
2. [Architecture](#architecture)
3. [Prerequisites](#prerequisites)
4. [Lab values at a glance](#lab-values-at-a-glance)
5. [Walkthrough](#walkthrough)
   - [Step 1: Enable authenticators](#step-1-enable-authenticators)
   - [Step 2: Authenticator Enrollment Policy](#step-2-authenticator-enrollment-policy)
   - [Step 3: Authentication Policy requiring MFA](#step-3-authentication-policy-requiring-mfa)
   - [Step 4: Test enforcement against a real seeded user](#step-4-test-enforcement-against-a-real-seeded-user)
   - [Step 5: Run it against a real Okta org (Lab B)](#step-5-run-it-against-a-real-okta-org-lab-b)
6. [Troubleshooting](#troubleshooting)
7. [Security notes](#security-notes)
8. [Clean up](#clean-up)
9. [Skills demonstrated](#skills-demonstrated)
10. [Extension ideas](#extension-ideas)
11. [References](#references)

---

## What you will learn

- The difference between the two policy types that both have to be configured before MFA actually works: the **Authenticator Enrollment Policy** (which factors a user is allowed or required to enroll in) and the **Authentication Policy** (when MFA is demanded at sign-in) — configuring only one of them is a common gap that leaves MFA silently unenforced
- Why scoping a new Authentication Policy to **one app** first, rather than setting it as the org-wide default immediately, is the safer rollout order — an unscoped default policy applies to your own next login too, with no one else around to unlock a Developer/Integrator org if something's misconfigured
- How Okta Verify's enrollment (push + TOTP) and Email Authentication fit together as a minimum-one-of-two enrollment requirement
- Reading an MFA enforcement decision as a sequence of events (password accepted → second factor demanded → factor verified → session granted) instead of a single pass/fail check
- Reusing this portfolio's **existing seeded identities** (Jason Stewart, John Peterson, Michael Fowler) as the test subjects for a new control, instead of creating fresh throwaway accounts for every lab

## Architecture

```mermaid
flowchart TD
    subgraph Enrollment["Authenticator Enrollment Policy (Step 2)"]
        A[Password - always required] 
        B["Okta Verify<br/>(push + TOTP) - OPTIONAL"]
        C["Email Authentication - REQUIRED"]
        D{"min. 1 of Okta Verify / Email"}
        B --> D
        C --> D
    end

    subgraph SignOn["Authentication Policy (Step 3)"]
        E["Sign-in attempt<br/>JasonStewart@outlook.com"] --> F["Password verified"]
        F --> G{"Lab MFA Policy<br/>factorMode: 2FA"}
        G -->|"no factor yet"| H["401 MFA_REQUIRED"]
        G -->|"factor verified"| I["Session granted<br/>mfa.challenge.verify logged"]
    end

    D -.enrolled factor satisfies.-> G
```

Enrollment (what a user *can* register) and enforcement (what a sign-in *demands*) are two separate policies evaluated at two separate moments — this lab builds and activates both, in that order, because an Authentication Policy requiring MFA is meaningless if no authenticator is enrolled to satisfy it.

## Prerequisites

- Python 3.9+ (verified on 3.13) and `pip install -r requirements.txt` (`flask`, `requests`)
- Nothing else for Lab A — it runs entirely against the local mock, no Okta account needed
- For Lab B (optional, real org): an Okta org with Admin Console access. The **Okta Integrator Free Plan** works and is free: <https://developer.okta.com/signup/>
- A smartphone with Okta Verify installed, only if you want to complete Lab B's live push-approval step rather than just configuring the policies

## Lab values at a glance

| Field | Value |
|---|---|
| Mock Okta API | `http://127.0.0.1:8780` |
| Seeded users (same identities used elsewhere in this portfolio) | Jason Stewart, John Peterson, Michael Fowler |
| Test subject for Step 4 | Jason Stewart — `JasonStewart@outlook.com` |
| Authenticators enabled | Okta Verify (push, TOTP), Email Authentication |
| Enrollment policy | Okta Verify optional, Email required, minimum 1 |
| Authentication policy | `Lab MFA Policy` — password + another factor, scoped to `LAB-MFA-Test-App` only |
| Real org used for Lab B | `integrator-5832766.okta.com` — Integrator Free Plan, 10 active-user cap |

---

## Walkthrough

> Terminal output below was captured by actually running `./run_lab_a.sh` against this repo's current code. IDs are generated per run, so yours will differ — the structure, status codes, and event names will not.

### Step 1: Enable authenticators

A fresh org only has Password active. This step turns on Okta Verify (push + TOTP) and Email Authentication — the two factors the enrollment and sign-on policies below depend on.

```bash
# from this folder (labs/06-mfa-policy-enforcement/)
pip install -r requirements.txt
./run_lab_a.sh
```

```
== starting mock Okta on :8780 ==

################## 1/4  Enable authenticators ##################
Authenticators before:
  Password               status=ACTIVE
  Okta Verify            status=INACTIVE
  Email Authentication   status=INACTIVE

Activating Okta Verify (push + TOTP)...
  Okta Verify -> ACTIVE (methods: ['push', 'totp'])
Activating Email Authentication...
  Email Authentication -> ACTIVE (methods: ['email_otp'])

Authenticators after:
  Password               status=ACTIVE
  Okta Verify            status=ACTIVE
  Email Authentication   status=ACTIVE
```

### Step 2: Authenticator Enrollment Policy

Controls which factors a user is allowed or required to enroll in — not when MFA is demanded (that's Step 3). This matters because skipping this step is the most common way an admin sets up an Authentication Policy that "requires MFA" against users who have never been given anything to enroll in.

```
################## 2/4  Authenticator Enrollment Policy ##################
Creating Authenticator Enrollment Policy...
  policy id: rst000004 (status: INACTIVE)
  activated -> status: ACTIVE

Requirement summary:
  Okta Verify : OPTIONAL
  Email       : REQUIRED
  Minimum authenticators required to enroll: 1 (Okta Verify or Email)
```

### Step 3: Authentication Policy requiring MFA

Creates a dedicated test app (`LAB-MFA-Test-App`) and an Authentication Policy rule requiring password + another factor (`factorMode: 2FA`), then assigns that policy to the app — scoped to one app, not the org default. See [Security notes](#security-notes) for why that scoping choice matters.

```
################## 3/4  Authentication Policy (require MFA) ##################
Creating target app 'LAB-MFA-Test-App'...
  app id: 0oa000006
Creating Authentication Policy 'Lab MFA Policy'...
  policy id: rst000007 (status: INACTIVE)
  activated -> status: ACTIVE
Assigning policy to app 0oa000006...
  LAB-MFA-Test-App accessPolicyId -> rst000007

Done. APP_ID=0oa000006 -- pass this to simulate_signin.py.
```

### Step 4: Test enforcement against a real seeded user

There's no public Okta API to "attempt a sign-in" on demand — real authentication happens interactively against Okta's hosted sign-in page. `simulate_signin.py`'s `--factor-verified` flag plays that part against the mock so the enforcement decision is visible without a browser: the first attempt is declined because no second factor has been presented yet; the second succeeds once the Okta Verify push is approved.

```
################## 4/4  Test sign-in as Jason Stewart ##################
--- attempt 1: password only (no second factor yet) ---
Attempting sign-in as JasonStewart@outlook.com -> app 0oa000006 (factor_verified=False)
  HTTP 401
  {
    "errorSummary": "Password accepted, but 'Lab MFA Policy' requires a second factor",
    "status": "MFA_REQUIRED"
  }

--- attempt 2: password + Okta Verify push approved ---
Attempting sign-in as JasonStewart@outlook.com -> app 0oa000006 (factor_verified=True)
  HTTP 200
  {
    "app": "LAB-MFA-Test-App",
    "mfaRequired": true,
    "status": "SUCCESS",
    "user": "JasonStewart@outlook.com"
  }
```

The mock logs this the same way Okta's own System Log would — a `mfa.challenge.verify` event on successful second-factor completion:

```
################## Bonus: audit trail (mock /_lab/events) ##################
[
    {
        "actor": "JasonStewart@outlook.com",
        "detail": "Okta Verify push approved",
        "eventType": "mfa.challenge.verify",
        "outcome": "SUCCESS",
        "target": "0oa000006",
        "time": "2026-12-02T01:15:11.465914+00:00"
    }
]
```

### Step 5: Run it against a real Okta org (Lab B)

Everything above runs against the mock so the lab is reproducible with zero Okta account. The same client code (`scripts/okta_client.py`) works unchanged against a real org — only the environment variables change:

```bash
export OKTA_ORG_URL=https://integrator-5832766.okta.com
export OKTA_API_TOKEN=<token created in Security > API > Tokens>
python3 scripts/configure_authenticators.py
python3 scripts/setup_enrollment_policy.py
python3 scripts/setup_mfa_policy.py
```

What follows is the console side of that same walkthrough, captured live against this portfolio's own org (`wgu-integrator-5832766`, Integrator Free Plan) on 2026-12-01 — not reused stock screenshots, and not the mock.

#### Screenshot 1: Admin Console home

Confirms the org and the 10-active-user cap (6/10 at capture time) — the same free-tier org used by this portfolio's other labs.

<img width="1456" alt="Admin Console home" src="images/01-admin-console-home.jpg" />

#### Screenshot 2: Security &gt; Authenticators &gt; Setup

Baseline state before this lab touches anything: Email, Okta Verify, Passkey (FIDO2 WebAuthn), and Password are all already **Active** in this org from earlier labs.

<img width="1456" alt="Authenticators Setup tab" src="images/02-authenticators-setup.jpg" />

#### Screenshot 3: A real validation error — Email Enrollment Policy

Setting Email's Enrollment to **Required** in the Authenticator Enrollment Policy and saving produced a genuine validation error, not a scripted one: Email's legacy "Used for" setting was still **Recovery in password policy rules**, and Okta won't let an authenticator be required for enrollment while it's scoped to recovery-only.

<img width="1456" alt="Email enrollment validation error" src="images/03-enrollment-policy-validation-error.jpg" />

#### Screenshot 4: The fix — Authenticators &gt; Setup &gt; Email &gt; Used for (legacy)

Fixed at the source: **Security > Authenticators > Setup**, Email's **Actions ▾ > Edit**, switching "Used for (legacy)" from *Recovery in password policy rules* to *Authentication and recovery*.

<img width="1456" alt="Email authenticator Used for legacy setting changed to Authentication and recovery" src="images/04-email-authenticator-used-for-fix.jpg" />

#### Screenshot 5: Enrollment Policy, saved successfully

Back in the Default Enrollment Policy's Edit modal, Email now accepts **Required**. Final state: Email and Password required, Okta Verify and Passkey optional.

<img width="1456" alt="Enrollment policy with Email and Password required" src="images/05-enrollment-policy-email-required.jpg" />

#### Screenshot 6: Security &gt; Authentication Policies &gt; App sign-in policies &gt; Create policy

`Lab MFA Policy`, described as requiring password + another factor for the Okta Workflows app — this portfolio's existing safe-to-reuse platform app (see [Group Access Management lab](../02-group-access/README.md)) rather than a new throwaway one.

<img width="1456" alt="Create policy dialog for Lab MFA Policy" src="images/06-create-lab-mfa-policy.jpg" />

#### Screenshot 7: Auto-generated Catch-all Rule

A real discrepancy from the originally-planned manual walkthrough: Okta's modern Identity Engine console **auto-generates** a Catch-all Rule requiring any 2 factor types the moment a new Authentication Policy is created — no separate "Add Rule" step was needed here, unlike the older manual flow this lab was modeled on.

<img width="1456" alt="Lab MFA Policy Catch-all Rule requiring 2 factor types" src="images/07-lab-mfa-policy-catchall-rule.jpg" />

#### Screenshot 8: Assigning the app — step-up authentication required

Adding Okta Workflows to the policy's Apps tab is itself a protected action: Okta demanded step-up verification (a passkey challenge, in a separate tab) before letting the assignment go through — the same step-up pattern that protects admin-role grants.

<img width="1456" alt="Add Apps to this Policy modal, Okta Workflows added after step-up verification" src="images/08-add-okta-workflows-step-up.jpg" />

#### Screenshot 9: Confirmed — app assigned

After step-up approval: "1 application is assigned to the policy," with Okta Workflows listed on the Apps tab.

<img width="1456" alt="Lab MFA Policy Apps tab showing Okta Workflows assigned" src="images/09-lab-mfa-policy-apps-assigned.jpg" />

Against the real org, the console steps line up one-to-one with the scripts above:

1. **Security > Authenticators** — enable Okta Verify (push + TOTP) and Email Authentication.
2. **Security > Authenticators > Enrollment** — edit the default policy: Email required, Okta Verify and Passkey optional (Screenshots 3–5 show the real "Used for (legacy)" wrinkle this hit and its fix).
3. **Security > Authentication Policies > App sign-in policies** — create a policy and assign it to a single test app rather than the org default. The console auto-generates a 2FA-requiring Catch-all Rule on creation (Screenshot 7), so no manual rule-authoring step is needed. Promote it to the org default only after confirming enrollment works for at least one real account — this org already carries three real users from this portfolio's other labs (Jason Stewart, John Peterson, Michael Fowler), so there's no need to create new ones to test with.
4. Assigning an app to the policy is a protected action requiring step-up authentication (Screenshot 8) — Okta asks for a fresh passkey/biometric check before the assignment completes.
5. **Your name (top right) > Settings > Extra Verification** — enroll Okta Verify on your own admin account, then open an incognito window and sign in to the test app to see the push prompt fire for real.
6. **Reports > System Log** — filter for `mfa.challenge.verify` to confirm the event this lab's mock reproduces in Step 4 above.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `simulate_signin.py` always returns `MFA_REQUIRED`, even with `--factor-verified` | `--app-id` doesn't match the app `setup_mfa_policy.py` printed, or it was run against a different mock process | Re-copy `APP_ID` from `setup_mfa_policy.py`'s output; restart the mock if state looks stale |
| Policy created but sign-in never demands a second factor | Policy was created but never activated, or the rule's `factorMode` wasn't set to `2FA` | Confirm `activate_policy` ran and check the rule's `actions.appSignOn.verificationMethod.factorMode` |
| Real-org Authentication Policy change locks you out of the Admin Console | An unscoped policy was set as the org default before an authenticator was enrolled on your own account | Enroll Okta Verify on your admin account **before** promoting any policy to default; Okta Integrator orgs have no secondary admin to unlock you |
| `okta_client.py` exits immediately with a usage message | `OKTA_ORG_URL` / `OKTA_API_TOKEN` not set | Export both — see [Lab values at a glance](#lab-values-at-a-glance) for the mock's values, or [Step 5](#step-5-run-it-against-a-real-okta-org-lab-b) for the real org |
| Real-org Okta Verify enrollment never shows a QR code | Enrolling from the same device/browser the Admin Console session is already in | Use **your name > Settings > Extra Verification** and scan with a second device's camera, or enroll from the End User Dashboard instead |
| `429` from the real org | Okta API rate limit | `okta_client.py` already retries using `X-Rate-Limit-Reset`; if it still fails, slow down and re-run |
| Enrollment Policy save fails: "you must first enable the email authenticator for authentication and recovery" | Email authenticator's legacy **Used for** setting is still *Recovery in password policy rules* | **Security > Authenticators > Setup**, Email's **Actions ▾ > Edit**, switch **Used for (legacy)** to *Authentication and recovery*, save, then retry the Enrollment Policy edit (see Screenshots 3–4 in [Step 5](#step-5-run-it-against-a-real-okta-org-lab-b)) |
| Assigning an app to an Authentication Policy opens a new tab and seems to hang | This is a protected action requiring step-up authentication | Approve the passkey/biometric prompt in the new tab; the assignment completes once step-up succeeds and the verification tab closes itself |

## Security notes

- **Scope before you default.** This lab's Authentication Policy is assigned to one dedicated app, never set as the org-wide default — an unscoped default change applies to the admin's own next login, and a Developer/Integrator org has no second admin to unlock a self-inflicted lockout.
- `okta_client.py` only ever reads the API token from the environment — it is never written to a file in this repo, and no token appears in this document.
- The mock's token (`lab-mock-token`) and all IDs in this document are local-only values with no validity outside a given run; nothing here is a usable credential.
- If you extend Step 5 to the real org, scope the API token as narrowly as the task allows and revoke it when you're done.
- This lab reuses three identities already seeded by other labs in this portfolio rather than creating new ones, so it doesn't touch the Integrator Free Plan's 10 active-user cap.

## Clean up

**Lab A (local mock):** nothing to clean up — `run_lab_a.sh` kills the mock process on exit (`trap cleanup EXIT`), and no state persists between runs.

**Lab B (real org), if you ran it:**

1. **Security > Authentication Policies**: delete `Lab MFA Policy` (or unassign it from the test app first, then delete the app from **Applications > Applications**).
2. **Security > Authenticators > Enrollment**: revert the default enrollment policy if you don't want to keep the Email-required rule.
3. **Security > Authenticators**: leave Okta Verify and Email Authentication enabled — deactivating them would un-enroll anyone who registered a factor during this lab, including your own admin account if you completed the live push test.

## Skills demonstrated

- Okta MFA architecture: the Authenticator Enrollment Policy vs. Authentication Policy distinction, and why both are required for enforcement to actually work
- Authenticator lifecycle: activating Okta Verify (push, TOTP) and Email Authentication, and setting enrollment requirements
- Authentication (sign-on) policy design: `factorMode: 2FA`, app-scoped rollout, and the safer order of operations before promoting a policy to an org default
- Reasoning about an access-control decision as a sequence of auditable events, not a single boolean
- Reusing existing lab identities across a portfolio instead of multiplying throwaway test accounts
- Python API client design: token auth from environment variables only, retry/backoff on 429 and 5xx, no secrets committed to source

## Extension ideas

- **Group-scoped enforcement:** instead of scoping the Authentication Policy to one app, scope the enrollment requirement by group (e.g. only `IT Administrators & Developers` from the [Group Access Management lab](../02-group-access/README.md) must enroll in Okta Verify)
- **Step-up authentication:** add a second rule to the policy that only demands MFA for a risky condition (new device, unfamiliar network) and leaves trusted sessions alone
- **FastPass / phishing-resistant factors:** extend `configure_authenticators.py` to enable FIDO2/WebAuthn and compare its enrollment requirements against Okta Verify
- **Automate the real-org promotion:** script the "promote from app-scoped to org-default" step from [Step 5](#step-5-run-it-against-a-real-okta-org-lab-b) itself, with a `--confirm` flag as a deliberate guardrail against doing it by accident
- **Correlate with the JML rules:** check whether `JML-Role-IT` members ([User Lifecycle Management lab](../03-user-lifecycle/README.md)) are exactly the population an IT-scoped MFA policy should target

## References

- Okta: [Authenticators](https://help.okta.com/oie/en-us/content/topics/identity-engine/authenticators/about-authenticators.htm)
- Okta: [Authenticator Enrollment Policies](https://help.okta.com/oie/en-us/content/topics/identity-engine/authenticators/configure-authenticator-enrollment-policy.htm)
- Okta: [Authentication policies](https://help.okta.com/oie/en-us/content/topics/identity-engine/policies/about-authentication-policies.htm)
- Okta: [About the System Log](https://help.okta.com/oie/en-us/content/topics/reports/topic-system-log.htm)
- This repo: [User Lifecycle Management lab](../03-user-lifecycle/README.md) for the seeded `Jason Stewart` identity reused as this lab's test subject

---

*Lab built and verified on 2026-12-01. Lab B's screenshots (Step 5) were captured the same day, live against this portfolio's own Okta org — not mocked, not stock images.*
