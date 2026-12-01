# Okta Lifecycle Management and Provisioning Lab

Automate three pieces of identity lifecycle work that sit on top of Joiner-Mover-Leaver: dynamic entitlement assignment via group rules, SCIM 2.0 provisioning to a downstream app, and the real distinction between suspended, deactivated, and deleted users.

| | |
|---|---|
| **Pattern** | Dynamic group rules + SCIM 2.0 provisioning + Okta lifecycle state machine |
| **Identity source** | Okta Integrator Free Plan (`integrator-5832766.okta.com`) |
| **Downstream target** | Custom SCIM 2.0 app (included in this repo) |
| **Time to complete** | ~10 minutes (Lab A, local) / ~20 minutes (Lab B, real org) |
| **Difficulty** | Intermediate |
| **Cost** | Free |

Full working code: [`lifecycle-provisioning-lab/`](lifecycle-provisioning-lab/)

---

## Table of contents

1. [What you will learn](#what-you-will-learn)
2. [Architecture](#architecture)
3. [Prerequisites](#prerequisites)
4. [Lab values at a glance](#lab-values-at-a-glance)
5. [Walkthrough](#walkthrough)
   - [Step 1: Start the local environment](#step-1-start-the-local-environment)
   - [Step 2: Dynamic group rule (entitlement assignment)](#step-2-dynamic-group-rule-entitlement-assignment)
   - [Step 3: SCIM provisioning to a downstream app](#step-3-scim-provisioning-to-a-downstream-app)
   - [Step 4: Deprovisioning edge cases (suspend vs. deactivate vs. delete)](#step-4-deprovisioning-edge-cases-suspend-vs-deactivate-vs-delete)
   - [Step 5: Group Push vs. Group Rules](#step-5-group-push-vs-group-rules)
   - [Step 6: Run it against a real Okta org (Lab B)](#step-6-run-it-against-a-real-okta-org-lab-b)
6. [Troubleshooting](#troubleshooting)
7. [Security notes](#security-notes)
8. [Clean up](#clean-up)
9. [Skills demonstrated](#skills-demonstrated)
10. [Extension ideas](#extension-ideas)
11. [References](#references)

---

## What you will learn

- Create an API-driven **dynamic group rule** that assigns users to a group from a profile attribute, and understand exactly when Okta evaluates it (activation, not creation)
- Provision an identity into a **downstream SCIM 2.0 application** using the real wire format (`POST /scim/v2/Users`, `PATCH` with a partial `active` update), and why a lab has to play Okta's part to show those calls at all
- Walk the full **Okta lifecycle state machine** — staged, active, suspended, deactivated, deleted — and prove the guardrail that blocks deleting a user before it is deactivated
- Draw the real line between **Group Rules** (API-driven) and **Group Push** (console-only, per-app) so you can answer that distinction correctly in an interview
- Point the same client code at a **real Okta org** instead of the mock, and what changes (and what doesn't) when you do

## Architecture

```mermaid
flowchart TD
    subgraph Entitlement["Dynamic entitlement (Step 2)"]
        A["profile.department == 'Engineering'"] --> B["Group Rule<br/>evaluated on activation + every create/update after"]
        B --> C["LAB-Engineering-Apps<br/>group membership"]
    end

    subgraph Provisioning["SCIM provisioning (Step 3)"]
        D["User created / deactivated in Okta"] --> E["Provisioning engine<br/>fires on assignment & lifecycle events"]
        E -->|"POST /scim/v2/Users"| F[("Downstream SCIM 2.0 app")]
        E -->|"PATCH active=false"| F
    end

    subgraph Lifecycle["Lifecycle state machine (Step 4)"]
        G[STAGED] --> H[ACTIVE]
        H --> I[SUSPENDED]
        I --> H
        H -->|deactivate| J[DEACTIVATED]
        J -->|"delete allowed only from here"| K[DELETED]
    end
```

The mock in this repo (`mock/mock_okta.py`) implements the same group-rule, lifecycle, and provisioning-trigger semantics as the real Okta API, so every call shown below is the exact call a real org makes — just against a local stand-in instead of a billed tenant.

## Prerequisites

- Python 3.9+ (verified on 3.13) and `pip install -r lifecycle-provisioning-lab/requirements.txt` (`flask`, `requests`)
- Nothing else for Lab A — it runs entirely against the local mock, no Okta account needed
- For Lab B (optional, real org): an Okta org with Admin Console access and permission to create an API token. The **Okta Integrator Free Plan** works: <https://developer.okta.com/signup/>
- For the full SCIM-push half of Lab B: a way to expose `scim-app/scim_server.py` publicly (for example `ngrok`), since Okta's provisioning engine needs a reachable URL to call — not required for the group-rule or lifecycle halves of Lab B

## Lab values at a glance

| Component | Value |
|---|---|
| Mock Okta API | `http://127.0.0.1:8778` |
| Downstream SCIM app | `http://127.0.0.1:8779/scim/v2` |
| SCIM bearer token (mock only) | `lab-scim-secret` |
| Seeded users | 6, split evenly Engineering / Finance |
| Dynamic group created (Step 2) | `LAB-Engineering-Apps` |
| Group rule expression | `profile.department=="Engineering"` |
| Deprovisioning demo user | `Lab Leaver`, department `Finance` (script defaults) |
| Real org used for Lab B | `integrator-5832766.okta.com` — Integrator Free Plan, 10 active-user cap |

---

## Walkthrough

> Terminal output below was captured by actually running `./run_lab_a.sh` against this repo's current code. IDs are randomly generated per run, so yours will differ — the structure and status codes will not.

### Step 1: Start the local environment

```bash
cd lifecycle-provisioning-lab
pip install -r requirements.txt
./run_lab_a.sh
```

This starts a local mock Okta API (users, groups, group rules) and a real SCIM 2.0 downstream application, seeded with 6 users split across Engineering and Finance, then runs all three demos below in order and cleans up both processes on exit.

```
== starting mock Okta on :8778 ==
== starting downstream SCIM app on :8779 ==
```

### Step 2: Dynamic group rule (entitlement assignment)

Creates a group, creates a rule matching `profile.department=="Engineering"`, and activates it — activation is the moment Okta evaluates existing users against the rule; new users that match on create are picked up automatically from then on.

```
################## 1/3  Dynamic group rule (entitlement assignment) ##################
Creating target group 'LAB-Engineering-Apps'...
  group id: 00g0000071708
Creating group rule: LAB rule: department=Engineering
  rule id: 0pr0000083119 (status: INACTIVE)
Activating rule (this is when Okta evaluates existing users)...
{
  "matched_users": [
    "00u000001c650",
    "00u0000035c42",
    "00u0000054772"
  ],
  "status": "ACTIVE"
}

Done. New users created with matching profile.department=='Engineering' will land in 'LAB-Engineering-Apps' automatically -- no manual group assignment step.
```

3 of the 6 seeded users (the Engineering half) were matched and assigned automatically, with no manual group-membership step.

### Step 3: SCIM provisioning to a downstream app

Creates a user in Okta, provisions that same identity into a separate SCIM 2.0 application using the real wire format (`POST /scim/v2/Users`), then deactivates the user in Okta and reflects it downstream with the same `PATCH {"active": false}` call Okta's own SCIM connector sends.

There is no public Okta API to trigger the provisioning engine on demand — in a real org it fires invisibly on assignment and lifecycle events — so this script plays Okta's part against the SCIM app so the exact calls are visible and verifiable, rather than only asserted.

```
################## 2/3  SCIM provisioning to a downstream app ########################
--- 1. Create user in Okta ---
okta user id: 00u0000096b2a status: ACTIVE

--- 2. Provision into the downstream SCIM app ---
SCIM app user id: 7e238ac5-425d-4b9e-b2a7-fbf44c10440c
  POST http://127.0.0.1:8779/scim/v2/Users

--- 3. Deactivate in Okta (the JML 'leaver' trigger) ---
okta user 00u0000096b2a is now DEACTIVATED

--- 4. Reflect deactivation to the downstream app via SCIM PATCH ---
  PATCH http://127.0.0.1:8779/scim/v2/Users/7e238ac5-425d-4b9e-b2a7-fbf44c10440c -> 200
{'active': False, 'emails': [{'primary': True, 'value': 'priya.shah@lab.local'}], 'id': '7e238ac5-425d-4b9e-b2a7-fbf44c10440c', 'meta': {'lastModified': '2026-12-01T03:15:01.245866+00:00', 'resourceType': 'User'}, 'name': {'familyName': 'Shah', 'givenName': 'Priya'}, 'schemas': ['urn:ietf:params:scim:schemas:core:2.0:User'], 'userName': 'priya.shah@lab.local'}

Done. The downstream app now shows active=false for this user, fully in sync with Okta, with no manual step in the target app.
```

### Step 4: Deprovisioning edge cases (suspend vs. deactivate vs. delete)

Walks a user through every real lifecycle transition, including proving the guardrail Okta enforces: a user cannot be deleted until it has been deactivated first.

```
################## 3/3  Deprovisioning: suspend vs deactivate vs delete ##############

--- Create user (STAGED) ---
user 00u000010b29e status=ACTIVE

--- Attempt to DELETE an ACTIVE user (should be refused) ---
Refused as expected: DELETE /api/v1/users/00u000010b29e -> 400: {"errorSummary":"Okta requires a user to be DEACTIVATED before it can be deleted (current status: ACTIVE)"}

--- SUSPEND (reversible hold, e.g. leave of absence) ---
user 00u000010b29e is now SUSPENDED -- sign-in blocked, nothing else changed

--- UNSUSPEND (back to work) ---
user 00u000010b29e is back to ACTIVE

--- DEACTIVATE (offboarding -- revokes app access & group membership) ---
user 00u000010b29e is now DEACTIVATED -- profile kept for audit, everything else revoked

--- DELETE (now allowed -- permanent, no undo) ---
user 00u000010b29e permanently removed

--- Confirm it's really gone ---
Confirmed: GET now 404s. Lifecycle demo complete.
```

Okta's delete guardrail was confirmed directly: the API rejected the delete attempt on an active user with a 400, and only allowed it once the user was deactivated first — this is real Okta API behavior, not a simplification the mock invented for the demo.

### Step 5: Group Push vs. Group Rules

Group Push (mirroring an Okta group's membership into a matching group inside a downstream app) is a console-configured, per-app feature with no general-purpose API — unlike group rules, which are fully API-driven. That distinction, plus how a custom SCIM app actually receives membership changes (`PATCH` on `/scim/v2/Groups/{id}`), is written up in full in [`lifecycle-provisioning-lab/docs/group-push-notes.md`](lifecycle-provisioning-lab/docs/group-push-notes.md), including the manual console steps for the cases where Group Push does apply.

### Step 6: Run it against a real Okta org (Lab B)

Everything above runs against the mock so the lab is reproducible with zero Okta account. The same client code (`scripts/okta_client.py`) works unchanged against a real org — only the environment variables change, because the client only ever reads `OKTA_ORG_URL` and `OKTA_API_TOKEN` from the environment and never writes a token to disk.

**Group rules, against the real org:**

```bash
export OKTA_ORG_URL=https://integrator-5832766.okta.com
export OKTA_API_TOKEN=<token created in Security > API > Tokens>
python3 scripts/setup_group_rules.py --department Engineering --group "Engineering-Apps"
```

This creates a real group and a real group rule in the org and activates it exactly as in Step 2 — the only difference is the users it matches are the org's actual seeded users instead of the mock's.

**Deprovisioning lifecycle, against the real org:**

```bash
python3 scripts/deprovisioning_lifecycle.py --first Lab --last Leaver --department Finance
```

`deprovisioning_lifecycle.py` creates its own throwaway `Lab Leaver` user before touching any lifecycle state — it never accepts a `--user-id` for an existing account, by design, so it cannot be pointed at a real employee by mistake. It then runs the identical suspend/unsuspend/deactivate/delete sequence from Step 4 against that one disposable user.

**SCIM provisioning, against the real org:**

This half needs a publicly reachable copy of `scim-app/scim_server.py` (for example behind `ngrok`), because Okta's provisioning engine calls out to it rather than being called:

1. Install the **SCIM 2.0 Test App (OAuth Bearer Token)** from the Okta Application catalog.
2. Run `scripts/create_scim_app_connection.py --app-id <id> --base-url <public-url>/scim/v2 --token <SCIM_BEARER_TOKEN>` to wire the app's provisioning connection to the running `scim_server.py`, or do the equivalent by hand in **Applications > [app] > Provisioning**.
3. Assign a user to the app and watch `scim_server.py`'s log for the real `POST`/`PATCH` calls Okta's provisioning engine sends — the same requests Step 3 plays manually against the mock.

This org (`integrator-5832766.okta.com`, Integrator Free Plan) already carries real, working dynamic group rules from a separate project in this portfolio (the JML leaver/mover role-assignment rules), which is the same `profile`-attribute-expression mechanism this lab's `setup_group_rules.py` automates — confirming the pattern holds beyond this lab's own script.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `setup_group_rules.py` creates the rule but no users land in the group | Rule created as `INACTIVE` and never activated | Activation, not creation, is what triggers evaluation of existing users — confirm the script calls `activate_group_rule` |
| `deprovisioning_lifecycle.py` fails on `DELETE` with a 400 | Trying to delete a user that is still `ACTIVE` or `SUSPENDED` | Deactivate first — Okta only allows delete from the `DEACTIVATED` state |
| SCIM `PATCH` returns 404 from the downstream app | Using the Okta user ID instead of the SCIM app's own user ID | Use the `id` returned from the app's `POST /scim/v2/Users` response, not Okta's `00u...` ID |
| `okta_client.py` exits immediately with a usage message | `OKTA_ORG_URL` / `OKTA_API_TOKEN` not set | Export both — see [Lab values at a glance](#lab-values-at-a-glance) for the mock's values, or [Step 6](#step-6-run-it-against-a-real-okta-org-lab-b) for the real org |
| Real-org group rule never matches new users | `profile.department` not actually set on the user, or rule still `INACTIVE` | Confirm the attribute value and the rule's status in **Directory > Groups > Rules** |
| `429` from the real org during a bulk-ish run | Okta API rate limit | `okta_client.py` already retries using `X-Rate-Limit-Reset`; if it still fails, slow down and re-run |
| SCIM provisioning section produces nothing in `scim_server.py`'s log | The app's base URL isn't publicly reachable from Okta | Confirm `ngrok` (or equivalent) is running and the URL in the app's Provisioning connection matches it exactly |

## Security notes

- `okta_client.py` only ever reads the API token from the environment — it is never written to a file in this repo, and no token appears in this document.
- `deprovisioning_lifecycle.py` creates its own throwaway lab user before touching any lifecycle state and never takes a `--user-id` for an existing account, on purpose — it cannot be pointed at a real employee's account.
- The mock's bearer token (`lab-scim-secret`) and all IDs in this document are local-only values with no validity outside a given run; nothing here is a usable credential.
- If you extend Step 6 to a real org, scope the API token as narrowly as the task allows and revoke it when you're done — it carries your admin rights for as long as it exists.
- This org enforces a 10 active-user cap (Integrator Free Plan); the real-org deprovisioning demo creates and fully deletes one throwaway user per run rather than leaving it in place.

## Clean up

**Lab A (local mock):** nothing to clean up — `run_lab_a.sh` kills both local processes on exit (`trap cleanup EXIT`), and no state persists between runs.

**Lab B (real org), if you ran it:**

1. **Directory > Groups**: delete the `Engineering-Apps` group created in Step 6 (deleting the group also removes its rule's target; delete the rule itself under **Directory > Groups > Rules** if it's still listed).
2. `deprovisioning_lifecycle.py` already deletes its own throwaway user as the last step of the script — confirm under **Directory > People** that no `Lab Leaver` user remains.
3. If you installed the **SCIM 2.0 Test App**, remove the Provisioning connection, then deactivate and delete the app from **Applications > Applications**.

## Skills demonstrated

- Dynamic group rules / attribute-based entitlement assignment, including the create-vs-activate distinction
- SCIM 2.0 provisioning protocol (create, update, deprovision) on both sides of the integration
- Okta user lifecycle state machine and its enforced transitions (including the delete-before-deactivate guardrail)
- Group Push vs. group rules — what's API-automatable vs. console-only, and why
- Python API client design: token auth from environment variables only, retry/backoff on 429 and 5xx, no secrets committed to source
- Running the same automation safely against both a disposable mock and a real, rate-limited, quota-constrained tenant

## Extension ideas

- **Group Push, for real:** install an OIN app that supports Push Groups and walk the console steps in [`group-push-notes.md`](lifecycle-provisioning-lab/docs/group-push-notes.md) end to end against this org
- **Scheduled deprovisioning:** wrap `deprovisioning_lifecycle.py`'s lifecycle calls in a scheduled job keyed off an HR feed's termination date, instead of a one-off script run
- **Multiple group rules with precedence:** add a second rule (e.g. `title`-based) and observe how Okta orders and resolves overlapping rule matches
- **SCIM error handling:** make `scim_server.py` return a realistic 409/429 and extend `scim_push_demo.py` to retry, matching `okta_client.py`'s pattern
- **Terraform the group rule:** express Step 2/6's rule as an `okta_group_rule` resource and diff it against the API-created version
- **Audit trail:** pull the Okta **System Log** for every event this lab generates (`group_rule.activated`, `user.lifecycle.*`, `application.user_membership.*`) and correlate it against the terminal output above

## References

- Okta: [Group Rules](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-create-group-rules.htm)
- Okta: [Lifecycle Management overview](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-lifecycle-overview.htm)
- Okta: [SCIM provisioning](https://developer.okta.com/docs/concepts/scim/)
- Okta Developer: [Users API — lifecycle operations](https://developer.okta.com/docs/reference/api/users/#lifecycle-operations)
- This repo: [`lifecycle-provisioning-lab/README.md`](lifecycle-provisioning-lab/README.md) for the full script-by-script reference, and [`group-push-notes.md`](lifecycle-provisioning-lab/docs/group-push-notes.md) for the Group Push deep dive

---

*Lab built and verified on 2026-11-30.*
