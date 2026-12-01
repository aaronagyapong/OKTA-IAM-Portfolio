# Okta User Lifecycle & Profile Management Lab

Create and manage a user account in Okta end to end: onboarding, profile and custom-attribute management, credential resets, the full active/suspended/deactivated status lifecycle, and audit verification in the System Log.

| | |
|---|---|
| **Pattern** | User onboarding, profile/attribute management, credential management, status lifecycle, audit logging |
| **Identity source** | Okta Integrator Free Plan (`integrator-5832766.okta.com`) |
| **Time to complete** | ~15 minutes |
| **Difficulty** | Beginner |
| **Cost** | Free |

---

## Table of contents

1. [What you will learn](#what-you-will-learn)
2. [Architecture](#architecture)
3. [Prerequisites](#prerequisites)
4. [Lab values at a glance](#lab-values-at-a-glance)
5. [Walkthrough](#walkthrough)
   - [Step 1: Navigate to Users](#step-1-navigate-to-users)
   - [Step 2: Create a new user](#step-2-create-a-new-user)
   - [Step 3: Verify the user and review the profile](#step-3-verify-the-user-and-review-the-profile)
   - [Step 4: Fix and populate a custom attribute](#step-4-fix-and-populate-a-custom-attribute)
   - [Step 5: Reset the user's password](#step-5-reset-the-users-password)
   - [Step 6: Temporary password generated](#step-6-temporary-password-generated)
   - [Step 7: Suspend and reactivate the user](#step-7-suspend-and-reactivate-the-user)
   - [Step 8: Deactivate the user](#step-8-deactivate-the-user)
   - [Step 9: Monitor the System Log](#step-9-monitor-the-system-log)
6. [Troubleshooting](#troubleshooting)
7. [Security notes](#security-notes)
8. [Clean up](#clean-up)
9. [Skills demonstrated](#skills-demonstrated)
10. [Extension ideas](#extension-ideas)
11. [References](#references)

---

## What you will learn

- Create a user through **Directory > People > Add person** and verify it in the directory
- Add a **custom profile attribute** in Profile Editor, and why a schema-only attribute with no populated value doesn't actually demonstrate anything
- Update a user's profile and watch Okta's **dynamic group rule engine** react automatically — the same `profile`-attribute mechanism used in this portfolio's [Group Access Management lab](Group%20Access%20Management%20-Okta.md) and [Lifecycle & Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md)
- Perform an admin-initiated **password reset** and understand one-time password mode
- Walk the full status lifecycle on a real user: **active → suspended → reactivated → deactivated**, and what each transition does and doesn't change
- Use the **System Log** to verify, after the fact, that every one of the above actions actually happened — including an automated event you didn't trigger directly

## Architecture

```mermaid
flowchart TD
    A["Create user<br/>Directory > People > Add person"] --> B["Profile & custom attributes<br/>(onboarding data)"]
    B -->|"department updated"| C{"Group Rule engine"}
    C -->|"department == 'IT'"| D["JML-Role-IT<br/>group membership"]
    B --> E["Credential management<br/>admin-initiated password reset"]
    E --> F["Suspend<br/>(temporary hold, reversible)"]
    F -->|unsuspend| E
    E --> G["Deactivate<br/>(offboarding)"]
    A --> H[("System Log")]
    B --> H
    D --> H
    E --> H
    F --> H
    G --> H
```

Every box on the left is an action an admin takes in the console; every one of them lands in the System Log on the right, which is how Step 9 verifies the rest of this document instead of just asserting it.

## Prerequisites

- An Okta org with Admin Console access. The **Okta Integrator Free Plan** works and is free: <https://developer.okta.com/signup/>
- Permission to create people, edit Profile Editor attributes, and read the System Log
- A spare seat under your plan's active-user cap (the Integrator Free Plan allows 10)

## Lab values at a glance

| Field | Value |
|---|---|
| Lab user | Jason Stewart |
| Username / primary email | `JasonStewart@outlook.com` |
| Custom attribute | Display name **Badge Number** (variable name `Jasonstewart`, inherited from how the attribute was originally created — see [Step 4](#step-4-fix-and-populate-a-custom-attribute)) |
| Badge Number value | `BADGE-10492` |
| Employee number | `E-10492` |
| Department | `IT` |
| Dynamic group matched on `department == "IT"` | `JML-Role-IT` |
| Real org used | `integrator-5832766.okta.com` — Integrator Free Plan, 10 active-user cap |

---

## Walkthrough

> Original screenshots (Steps 1–2, 5–6, 8) are from this lab's first pass through the Admin Console. Steps 3–4, 7, and 9 were re-verified and re-captured directly against the live org while writing this revision — see the note at the end of each of those steps for what changed.

### Step 1: Navigate to Users

Go to **Directory → People**.

<img width="1438" height="658" alt="people users" src="https://github.com/user-attachments/assets/0bb2e359-b512-41e8-843d-e5d7d0eb6eb2" />

### Step 2: Create a new user

Click **Add Person** and configure:

| Field | Value |
|---|---|
| First name | `Jason` |
| Last name | `Stewart` |
| Username | `JasonStewart@outlook.com` |
| Primary email | `Jasonstewart@outlook.com` |

<img width="696" height="741" alt="add a person" src="https://github.com/user-attachments/assets/2497bfa8-770c-4a43-885a-777c5560119f" />

### Step 3: Verify the user and review the profile

Confirm the user appears in the **People** dashboard, then open the profile and check the attributes that were set.

<img width="1244" height="683" alt="attributes" src="https://github.com/user-attachments/assets/b64b4669-1bd8-4949-badf-c90dbbf78427" />

> **Fixed in this revision:** the original document used this same screenshot twice, once for "verify in directory" and once for "review profile," as if they were two different steps. They're one step — confirming the user exists and confirming its attributes both happen on the same profile page — so they're combined here.

### Step 4: Fix and populate a custom attribute

Go to **Directory → Profile Editor → User (default) → Add Attribute** and define a string attribute. The original version of this lab created one with **display name `Jason Stewart`** — the same name as the test user — which reads like a copy-paste mistake rather than a real attribute, and the attribute was never actually given a value on any user, so the schema existed but nothing was demonstrated with it.

<img width="541" height="624" alt="string" src="https://github.com/user-attachments/assets/2b4756b3-207f-4d4d-8ec8-d52fc4542670" />

**What was fixed:** the attribute was renamed to a real use case and then actually populated:

1. In Profile Editor, opened the attribute and changed **Display name** to `Badge Number` with a description (`Physical access badge ID issued at onboarding`). The **variable name** (`Jasonstewart`) can't be changed after creation — Okta locks it — so it stays as the internal name while the display name and description now describe what it actually is.

<img width="1456" height="839" alt="Badge Number attribute renamed in Profile Editor" src="images-user-lifecycle/01-badge-number-attribute-renamed.jpg" />

2. On Jason Stewart's profile, set **Badge Number** to `BADGE-10492`, **Employee number** to `E-10492`, and **Department** to `IT` — giving the attribute (and two existing base attributes that were also sitting empty) an actual value for the first time.

<img width="1456" height="839" alt="Jason Stewart profile with Employee number, Department, and Badge Number populated" src="images-user-lifecycle/02-profile-updated-department-badge.jpg" />

Setting `Department = IT` immediately triggered this org's existing `JML-Role-IT` dynamic group rule — Jason Stewart was added to that group automatically, one second after the profile save, with no manual group-assignment step. This is confirmed directly in [Step 9](#step-9-monitor-the-system-log)'s System Log capture, and it's the same group-rule mechanism documented in depth in this portfolio's [Lifecycle & Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md#step-2-dynamic-group-rule-entitlement-assignment).

### Step 5: Reset the user's password

Click **Resend Password Email**, select **Create a temporary password**, ensure **Sign out user** is checked, and click **Reset password**.

<img width="469" height="600" alt="jason stewart" src="https://github.com/user-attachments/assets/91d185e7-8c23-4c02-a35a-7a0c0598abff" />

### Step 6: Temporary password generated

Verify a temporary password is generated and that the user must change it at next login — the account moves into **one-time password mode**.

<img width="554" height="285" alt="pass reset" src="https://github.com/user-attachments/assets/f714e951-06f6-442e-8075-02261707abce" />

### Step 7: Suspend and reactivate the user

The original lab never demonstrated this, despite listing "user updates and maintenance" as part of lifecycle management up front — suspend/reactivate is the transition an admin actually uses for a leave of absence or a temporary access hold, as distinct from offboarding.

1. **More Actions → Suspend.** Sign-in is blocked immediately; nothing else about the account changes.

<img width="1456" height="839" alt="Jason Stewart status showing Suspended with an Activate button" src="images-user-lifecycle/03-suspended-status.jpg" />

2. **Activate** (the button Okta shows for a suspended user) reverses it. Verified directly: after reactivating, the account returned to the exact same "Password reset — one-time password mode" status it was in before the suspend, confirming suspend/unsuspend is non-destructive to whatever state preceded it.

### Step 8: Deactivate the user

**More Actions → Deactivate**, then confirm. This is offboarding: app access and group memberships are revoked, but the profile is kept for audit purposes (contrast with *delete*, covered in the [Lifecycle & Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md#step-4-deprovisioning-edge-cases-suspend-vs-deactivate-vs-delete), which is permanent).

<img width="479" height="226" alt="deactivate" src="https://github.com/user-attachments/assets/74591b64-0f0b-4080-9039-64f855688e75" />

> **Note on this revision:** Jason Stewart was intentionally left active (cycled through suspend/reactivate in Step 7, not deactivated) rather than deactivated again here. Deactivating a real directory user is the one step in this lab that isn't easily reversible from the console in the same way suspend is, so it's left as the deliberate, final action for whoever is reproducing the lab to take themselves, rather than something this revision re-triggers automatically. The screenshot above is the actual confirmation dialog from when this lab was first run.

### Step 9: Monitor the System Log

Go to **Reports → System Log** and filter on the user. Verify the actions above actually happened — don't just assume the console click worked.

<img width="1456" height="839" alt="System Log showing Update user profile, automatic group rule assignment, Suspend, Clear user session, and Unsuspend events for Jason Stewart" src="images-user-lifecycle/04-system-log-live-events.jpg" />

This capture is from re-verifying this document: it shows the **Update user profile** event from Step 4, followed one second later by an **Add user to group membership** event with actor `Okta System (SystemPrincipal)` — that's the `JML-Role-IT` dynamic group rule firing on its own, not a manual assignment — followed by the **Suspend**, **Clear user session**, and **Unsuspend** events from Step 7. Each event's actor, target, and SUCCESS/FAILURE outcome is exactly what you'd pull for an access-review or incident-investigation audit trail.

> **Note:** the System Log's default date range only covers the last several days. If you don't see a user's original creation or earlier events, widen the **From** date — and be aware the Integrator Free Plan has a limited retention window, so very old events may not be queryable at all.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Custom attribute doesn't show up on any user's profile view | It was added to the schema but never assigned a value | Edit the user's profile and set a value — an attribute definition with no data proves nothing |
| Dynamic group rule doesn't fire after a profile edit | The rule is still `INACTIVE`, or you're looking for the assignment before the save finished | Confirm the rule's status under **Directory > Groups > Rules**; check the System Log a few seconds after the save, not before |
| Reactivating a suspended user doesn't restore their original status | It should — unsuspend returns the account to whatever state it was in before the suspend | Re-check in **Directory > People**; if it's genuinely wrong, compare the System Log's `Suspend` and `Unsuspend` event targets to confirm they're the same user |
| System Log shows only a handful of recent events | Default date range is narrow, or the plan's retention window has aged out older events | Widen **From**/**To** in the System Log filter; accept that very old events may be gone on a free-tier org |
| Temporary password email never arrives | Email delivery delay, or the address is a real inbox you don't control (as with this lab's `@outlook.com` placeholder) | Use **View Logs** to confirm the `Reset password` event fired; the console's generated temporary password is valid even if the email itself is delayed or undeliverable |
| "Deactivate" is greyed out or missing from the menu | User is already deactivated | Check current status first — **Directory > People**, filter by status |

## Security notes

- `Jason Stewart` is a disposable, clearly-labeled lab account. Never copy this pattern onto a real employee's record, and never reuse a placeholder like this as a template that silently becomes a real account.
- The generated temporary password puts the account in one-time password mode and is a live credential for as long as it's unused — don't leave an unredacted, still-valid temporary password visible in a shared screenshot or committed to a repo.
- Renaming a custom attribute's display name doesn't change its underlying variable name or stored data — don't assume a rename retroactively fixes how the value is referenced in code, Expression Language, or API payloads elsewhere.
- Suspending a user blocks sign-in but leaves app assignments and group memberships intact; it is not a substitute for deactivation when the goal is actually revoking access.
- This org enforces a 10 active-user cap (Integrator Free Plan); clean up lab accounts you don't need so they don't eat into that headroom for other labs in this portfolio.

## Clean up

1. If you don't want `Jason Stewart` counted toward your active-user cap or sitting in `JML-Role-IT`, deactivate the user: **Directory > People > Jason Stewart > More Actions > Deactivate**, then **Delete** from the deactivated-users list if you want it gone entirely.
2. If you added the `Badge Number` custom attribute solely to follow along, remove it from **Directory > Profile Editor > User (default) > Attributes** — note this clears the value for every user that had it set.
3. No applications, groups, or policies outside the ones named above were created by this lab, so there's nothing else to tear down.

## Skills demonstrated

- User lifecycle management: onboarding, profile maintenance, credential reset, suspend/reactivate, deactivation
- Custom attribute configuration in Profile Editor — including diagnosing and fixing a schema-only attribute that was never actually populated
- Recognizing and correcting a real misconfiguration (a confusingly-named, unused custom attribute) rather than just documenting it as-is
- Cross-referencing a live dynamic group rule's behavior against this portfolio's other labs on the same mechanism
- Identity activity monitoring and audit verification via the Okta System Log
- Okta Admin Console usage end to end

## Extension ideas

- **Automate onboarding:** recreate Steps 1–4 with the Okta API or Okta Workflows instead of console clicks, and compare effort/auditability
- **Enumerated custom attribute:** redo Step 4 using the "Define enumerated list of values" option (e.g., a `Clearance Level` attribute) instead of a free-text string
- **Tie Badge Number to a downstream system:** push it through SCIM to a physical-access-control app, using the same pattern as the [Lifecycle & Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md)
- **Scheduled access reviews:** build a report or Workflow that flags users with a populated custom attribute but no matching group membership, to catch the exact gap this revision found
- **Log streaming:** forward the events from Step 9 to a SIEM via Okta's Log Streaming instead of reading the System Log UI by hand

## References

- Okta: [Life cycle management overview](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-lifecycle-overview.htm)
- Okta: [Add custom user profile attributes](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-add-custom-user-profile-attributes.htm)
- Okta: [Reset a user's password](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-reset-user-password.htm)
- Okta: [About the System Log](https://help.okta.com/oie/en-us/content/topics/reports/topic-system-log.htm)
- This repo: [Group Access Management lab](Group%20Access%20Management%20-Okta.md) and [Lifecycle & Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md) for the dynamic group rule mechanism referenced in Step 4

---

*Lab built and verified on 2026-11-30.*
