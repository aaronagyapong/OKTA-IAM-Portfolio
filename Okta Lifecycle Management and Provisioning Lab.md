# Okta-Lifecycle-Management-and-Provisioning-Lab
Automate three pieces of identity lifecycle work that sit on top of Joiner-Mover-Leaver: dynamic entitlement assignment via group rules, SCIM provisioning to a downstream app, and the real distinction between suspended, deactivated, and deleted users.

Full working code: [`lifecycle-provisioning-lab/`](lifecycle-provisioning-lab/)

This lab runs against a local mock of the Okta APIs plus a real SCIM 2.0 downstream app, both included in the repo — no Okta org required to reproduce every step below. (A real-org path is also documented in the lab's own README for when one is available.)

Lifecycle & provisioning automation covers:

Dynamic group rules (attribute-based entitlement assignment)

SCIM 2.0 provisioning to a downstream application (create + deactivate)

User lifecycle edge cases: suspended vs. deactivated vs. deleted

Step 1 — Start the local environment

Run:
`./run_lab_a.sh`

This starts a local mock Okta API (users, groups, group rules) and a real SCIM 2.0 downstream application, seeded with 6 users split across Engineering and Finance.

```
== starting mock Okta on :8778 ==
== starting downstream SCIM app on :8779 ==
```

Step 2 — Dynamic Group Rule (Entitlement Assignment)

Creates a group, creates a rule matching `profile.department=="Engineering"`, and activates it — the activation step is what Okta evaluates existing users against.

```
################## 1/3  Dynamic group rule (entitlement assignment) ##################
Creating target group 'LAB-Engineering-Apps'...
  group id: 00g0000074dbb
Creating group rule: LAB rule: department=Engineering
  rule id: 0pr0000087eeb (status: INACTIVE)
Activating rule (this is when Okta evaluates existing users)...
{
  "matched_users": [
    "00u0000011f17",
    "00u000003b534",
    "00u0000050c79"
  ],
  "status": "ACTIVE"
}

Done. New users created with matching profile.department=='Engineering' will land in 'LAB-Engineering-Apps' automatically -- no manual group assignment step.
```

3 seeded Engineering users were matched and assigned automatically, with no manual group membership step.

Step 3 — SCIM Provisioning to a Downstream App

Creates a user in Okta, provisions that same identity into a separate SCIM 2.0 application using the real wire format (`POST /scim/v2/Users`), then deactivates the user in Okta and reflects it downstream with the same `PATCH {"active": false}` call Okta's own SCIM connector sends.

```
################## 2/3  SCIM provisioning to a downstream app ########################
--- 1. Create user in Okta ---
okta user id: 00u000009cd60 status: ACTIVE

--- 2. Provision into the downstream SCIM app ---
SCIM app user id: e42d4d76-75b6-4b46-8a7d-7c9462c073d1
  POST http://127.0.0.1:8779/scim/v2/Users

--- 3. Deactivate in Okta (the JML 'leaver' trigger) ---
okta user 00u000009cd60 is now DEACTIVATED

--- 4. Reflect deactivation to the downstream app via SCIM PATCH ---
  PATCH http://127.0.0.1:8779/scim/v2/Users/e42d4d76-75b6-4b46-8a7d-7c9462c073d1 -> 200
{'active': False, 'emails': [{'primary': True, 'value': 'priya.shah@lab.local'}], 'id': 'e42d4d76-75b6-4b46-8a7d-7c9462c073d1', 'meta': {'lastModified': '2026-12-01T00:39:25.161124+00:00', 'resourceType': 'User'}, 'name': {'familyName': 'Shah', 'givenName': 'Priya'}, 'schemas': ['urn:ietf:params:scim:schemas:core:2.0:User'], 'userName': 'priya.shah@lab.local'}

Done. The downstream app now shows active=false for this user, fully in sync with Okta, with no manual step in the target app.
```

The downstream application now reflects `active: false` for this user with no manual step taken inside that app.

Step 4 — Deprovisioning Edge Cases (Suspended vs. Deactivated vs. Deleted)

Walks a user through every real lifecycle transition, including proving the guardrail Okta enforces: a user cannot be deleted until it has been deactivated first.

```
################## 3/3  Deprovisioning: suspend vs deactivate vs delete ##############

--- Create user (STAGED) ---
user 00u000010ed47 status=ACTIVE

--- Attempt to DELETE an ACTIVE user (should be refused) ---
Refused as expected: DELETE /api/v1/users/00u000010ed47 -> 400: {"errorSummary":"Okta requires a user to be DEACTIVATED before it can be deleted (current status: ACTIVE)"}

--- SUSPEND (reversible hold, e.g. leave of absence) ---
user 00u000010ed47 is now SUSPENDED -- sign-in blocked, nothing else changed

--- UNSUSPEND (back to work) ---
user 00u000010ed47 is back to ACTIVE

--- DEACTIVATE (offboarding -- revokes app access & group membership) ---
user 00u000010ed47 is now DEACTIVATED -- profile kept for audit, everything else revoked

--- DELETE (now allowed -- permanent, no undo) ---
user 00u000010ed47 permanently removed

--- Confirm it's really gone ---
Confirmed: GET now 404s. Lifecycle demo complete.
```

Okta's delete guardrail was confirmed directly: the API rejected the delete attempt on an active user with a 400, and only allowed it once the user was deactivated first.

Step 5 — Group Push vs. Group Rules

Group Push (mirroring an Okta group's membership into a matching group inside a downstream app) is a console-configured, per-app feature with no general-purpose API — unlike group rules, which are fully API-driven. That distinction, plus how a custom SCIM app actually receives membership changes (`PATCH` on `/scim/v2/Groups/{id}`), is written up in [`lifecycle-provisioning-lab/docs/group-push-notes.md`](lifecycle-provisioning-lab/docs/group-push-notes.md).

Result

Lifecycle and provisioning automation completed end to end:
Dynamic group rule created, activated, and matched existing users
User provisioned into a downstream SCIM 2.0 application
Deactivation propagated downstream via SCIM PATCH
Suspend / unsuspend / deactivate / delete all exercised against real lifecycle guardrails
Delete-before-deactivate guardrail verified directly via a rejected API call

Skills Demonstrated

Dynamic group rules / attribute-based entitlement assignment

SCIM 2.0 provisioning protocol (create, update, deprovision) on both sides of the integration

Okta user lifecycle state machine and its enforced transitions

Group Push vs. group rules — what's API-automatable vs. console-only, and why

Python API client design: token auth, retry/backoff, environment-based secrets
