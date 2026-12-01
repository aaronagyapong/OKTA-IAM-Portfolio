# Okta Group Access Management

Model three business-aligned groups in Okta, use them to control application access instead of assigning apps user-by-user, and delegate scoped admin rights to one of those groups instead of handing out org-wide admin.

| | |
|---|---|
| **Pattern** | Group-based access control (direct group-to-app assignment + group-based admin role delegation) |
| **Identity Provider** | Okta Integrator Free Plan (Admin Console, 2026.46) |
| **Time to complete** | ~25 minutes |
| **Difficulty** | Beginner / Intermediate |
| **Cost** | Free |

---

## Table of contents

1. [What you will learn](#what-you-will-learn)
2. [Architecture](#architecture)
3. [Prerequisites](#prerequisites)
4. [Lab values at a glance](#lab-values-at-a-glance)
5. [Walkthrough](#walkthrough)
   - [Step 1: Create the groups](#step-1-create-the-groups)
   - [Step 2: Verify the groups list](#step-2-verify-the-groups-list)
   - [Step 3: Add a user to IT Administrators & Developers](#step-3-add-a-user-to-it-administrators--developers)
   - [Step 4: Assign IT Administrators & Developers to an application](#step-4-assign-it-administrators--developers-to-an-application)
   - [Step 5: Give the other two groups a real purpose](#step-5-give-the-other-two-groups-a-real-purpose)
   - [Step 6: Delegate scoped admin rights with a group-based admin role](#step-6-delegate-scoped-admin-rights-with-a-group-based-admin-role)
   - [Step 7: Verify the final state](#step-7-verify-the-final-state)
6. [Group rules vs. direct group-to-app assignment](#group-rules-vs-direct-group-to-app-assignment)
7. [Troubleshooting](#troubleshooting)
8. [Security notes](#security-notes)
9. [Clean up](#clean-up)
10. [Skills demonstrated](#skills-demonstrated)
11. [Extension ideas](#extension-ideas)
12. [References](#references)

---

## What you will learn

- Create business-aligned Okta groups and use them — not individual user assignment — as the unit of app access
- Assign an application to a group so every current and future member inherits access automatically
- Read and interpret a group's **People**, **Applications**, and **Admin roles** tabs
- Delegate a *standard admin role* to a group instead of to individual users, and constrain it to specific resources (the group's members only get admin rights over what you scope them to — not the whole org)
- Tell apart two different ways Okta keeps a group populated: **manual assignment** (this lab) vs. **dynamic group rules** (attribute-based, covered in the [lifecycle lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md))

## Architecture

```mermaid
flowchart LR
    subgraph People
        JS[Jason Stewart]
        JP[John Peterson]
        MF[Michael Fowler]
    end

    subgraph Groups
        IT[IT Administrators & Developers]
        FIN[Finance and Accounting]
        ADM[Administrators and User]
    end

    subgraph Apps_and_Roles [Apps & Admin Roles]
        WF[Okta Workflows]
        WFO[Okta Workflows OAuth]
        HD["Help Desk Administrator<br/>(scoped to Finance and Accounting)"]
    end

    JS --> IT --> WF
    JP --> FIN --> WFO
    MF --> ADM --> WF
    ADM -. group-based admin role .-> HD
    HD -. manages users in .-> FIN
```

Access flows from **person → group → application**, not person → application directly. Add or remove someone from a group and their app access (and, for the Administrators and User group, their admin rights) changes with them — no per-app clicking required. The dotted lines show the admin-role layer: members of *Administrators and User* don't get admin rights over the whole org, only over the one group they're scoped to.

## Prerequisites

- An Okta org with Admin Console access. The **Okta Integrator Free Plan** works and is free: <https://developer.okta.com/signup/>
- A handful of existing directory users to assign (this lab reuses users seeded by other labs in this repo — any active or staged users work)
- A modern browser

## Lab values at a glance

| Group | Description | Member | Application | Admin role |
|---|---|---|---|---|
| `IT Administrators & Developers` | Administrator and Developer Access - shared resource | Jason Stewart | Okta Workflows | — |
| `Finance and Accounting` | Finance & Accounting team - access to finance/ERP-style applications | John Peterson | Okta Workflows OAuth | — |
| `Administrators and User` | Administrators and privileged users - members receive scoped admin rights via group-based admin role assignment | Michael Fowler | Okta Workflows | **Help Desk Administrator**, scoped to the `Finance and Accounting` group |

All three groups are plain, manually-managed groups (no group rule populates them) — see [Group rules vs. direct group-to-app assignment](#group-rules-vs-direct-group-to-app-assignment) for when you'd reach for a rule instead.

---

## Walkthrough

> Screenshots were taken in the Okta Admin Console, version 2026.46. Account details and org identifiers are redacted.

### Step 1: Create the groups

1. Go to **Directory > Groups**.
2. Click **Add group** and create each of the following, one at a time:
   - `IT Administrators & Developers`
   - `Finance and Accounting`
   - `Administrators and User`

<img width="1377" height="481" alt="Add group dialog" src="https://github.com/user-attachments/assets/acc8c9a9-0023-42fc-8484-b6f1f7945414" />

> A group with no description still works, but an empty description is the first thing that makes a group list unreadable six months later. [Step 5](#step-5-give-the-other-two-groups-a-real-purpose) adds one to each group that's missing it.

### Step 2: Verify the groups list

Confirm all three groups appear in **Directory > Groups** before moving on.

<img width="1369" height="477" alt="Groups list showing the three new groups" src="https://github.com/user-attachments/assets/0ed0c576-6c5c-4598-932e-062ad04af1f9" />

### Step 3: Add a user to IT Administrators & Developers

1. Open **IT Administrators & Developers**.
2. On the **People** tab, click **Assign people**.
3. Add a user (this lab uses **Jason Stewart**, seeded by the [User Lifecycle Management lab](User%20Lifecycle%20Management%20Okta.MD)).

<img width="1364" height="653" alt="Assign people dialog for IT Administrators & Developers" src="https://github.com/user-attachments/assets/ce9d17d4-1977-442d-ad78-8a02224b7b6f" />

### Step 4: Assign IT Administrators & Developers to an application

This is the step that actually demonstrates *group access management*: instead of assigning an app to Jason Stewart individually, assign it to the group he's a member of.

1. Go to **Applications > Applications > Okta Workflows > Assignments**.

<img width="1341" height="603" alt="Okta Workflows application Assignments tab" src="https://github.com/user-attachments/assets/1524dcf0-0590-4be6-a15a-c794c1d483d7" />

2. Click **Assign > Assign to Groups**.
3. Select **IT Administrators & Developers** and confirm.

<img width="1323" height="599" alt="Assign to Groups dialog with IT Administrators & Developers selected" src="https://github.com/user-attachments/assets/2159fd19-067b-4445-95b0-9b8b7e6c1791" />

Every current member of the group — and anyone added to it later — now has Okta Workflows without a separate per-user assignment. This is the entire point of group-based access management: the group is the unit of access, not the person.

### Step 5: Give the other two groups a real purpose

The original pass at this lab stopped after Step 4 — it created `Finance and Accounting` and `Administrators and User` but never did anything with them. A group with zero members, zero apps, and no description isn't a demonstration of anything. This step closes that gap.

**5a. Add a description to each group.**

Open each group, click **Actions > Edit**, and fill in the **Description** field:

| Group | Description |
|---|---|
| `Finance and Accounting` | `Finance & Accounting team - access to finance/ERP-style applications (LAB group)` |
| `Administrators and User` | `Administrators and privileged users - members receive scoped admin rights via group-based admin role assignment (LAB group)` |

**5b. Assign a member to each group.**

- `Finance and Accounting` → **John Peterson**
- `Administrators and User` → **Michael Fowler**

<img width="1456" height="839" alt="Finance and Accounting group People tab showing John Peterson and the new description" src="images-group-access/02-finance-accounting-people.jpg" />

<img width="1456" height="839" alt="Administrators and User group People tab showing Michael Fowler and the new description" src="images-group-access/04-administrators-and-user-people.jpg" />

**5c. Assign an application to each group.**

- `Finance and Accounting` → **Okta Workflows OAuth** (a distinct app from the one IT uses, so the two groups are clearly scoped differently)
- `Administrators and User` → **Okta Workflows** (the same app the IT group uses — a common, realistic pattern: several groups sharing one collaboration/automation tool, each for its own reason)

<img width="1456" height="839" alt="Finance and Accounting group Applications tab showing Okta Workflows OAuth assigned" src="images-group-access/03-finance-accounting-applications.jpg" />

<img width="1456" height="839" alt="Administrators and User group Applications tab showing Okta Workflows assigned" src="images-group-access/05-administrators-and-user-applications.jpg" />

> Why not reuse the `Lab - SAML SSO` app from the [SAML SSO lab](OKTA%20SAML%202.0%20SSO.md) here? That lab's own clean-up step removes its assignments and deactivates the app — borrowing it for this lab would mean one lab's teardown silently breaks another lab's documented state. `Okta Workflows` and `Okta Workflows OAuth` are built-in platform apps with no lab-specific lifecycle, so they're safe to reuse across labs in this repo.

### Step 6: Delegate scoped admin rights with a group-based admin role

`Administrators and User` is the group name — so give it something administrative to do. Okta lets you grant a **standard admin role to a group** instead of to individual admins, and (for roles that support it) constrain that role to specific groups or apps rather than the whole org. This is real delegated administration: a helpdesk team that can manage *one* business unit's users without being full org admins.

1. Open **Administrators and User > Admin roles**.
2. Click **Edit group assignments**.
3. Click **Add assignment**.
4. For **Role**, select **Help Desk Administrator**.
5. Okta shows a notice that standard roles can't be constrained to an arbitrary resource set — only to specific **apps or groups**. Click **Edit** next to **Groups**.
6. Search for and add **Finance and Accounting**, then **Confirm**.
7. Click **Save Changes**. Expect a step-up verification prompt (passkey/MFA) — granting admin rights is a sensitive action and Okta re-checks the session before committing it.

<img width="1456" height="839" alt="Administrators and User group Admin roles tab showing Help Desk Administrator scoped to Finance and Accounting" src="images-group-access/06-administrators-and-user-admin-roles.jpg" />

Every member of `Administrators and User` (currently Michael Fowler) can now reset passwords, unlock accounts, and perform other help-desk actions **only for members of `Finance and Accounting`** — not for the whole org, and not for `IT Administrators & Developers`. Okta also auto-assigns the **Okta Admin Console** app to the group so its members can actually reach the console they now have partial rights in; that's why the group's application count goes up even though you only explicitly assigned one app.

### Step 7: Verify the final state

Back on **Directory > Groups**, all three groups now show real people and application counts instead of zeros.

<img width="1456" height="839" alt="Groups list showing people and application counts for all three groups" src="images-group-access/01-groups-list-final.jpg" />

<img width="1456" height="839" alt="IT Administrators & Developers People tab showing Jason Stewart" src="images-group-access/07-it-administrators-developers-people.jpg" />

---

## Group rules vs. direct group-to-app assignment

This lab uses **manual, direct** group-to-app and group-to-admin-role assignment: a human put Jason Stewart, John Peterson, and Michael Fowler into their groups by hand. That's the right tool when membership is small, stable, and decided case-by-case (a help-desk delegation, a one-off admin grant).

The alternative is a **dynamic group rule**: Okta evaluates a condition against user profile attributes (e.g. `profile.department == "Finance"`) and adds matching users to a group automatically, with no manual step. This org already has three such rules from a separate project — `JML Rule - Clinical`, `JML Rule - Finance`, `JML Rule - IT` (visible under **Directory > Groups > Rules**) — which populate the `JML-Role-*` groups used in the [Joiner-Mover-Leaver automation](https://github.com/aaronagyapong/OKTA-JML-AUTOMATION) project. The [Lifecycle Management and Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md) in this repo builds and activates one of these rules end to end via the API, and explains **Group Push** (the console-only feature that mirrors a group's membership into a downstream app) as a third option alongside rules and manual assignment.

Rule of thumb: reach for a group rule when membership should track an attribute you already trust (department, title, cost center); use manual assignment — as in this lab — when a human is the source of truth for who belongs.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| New group member doesn't see the assigned app | Group-to-app assignment propagates almost instantly, but the user's own app dashboard may be cached | Have the user refresh or sign out/in; confirm the assignment on **Applications > [app] > Assignments** |
| "Standard roles cannot be constrained to resource sets" | You tried to scope a role (like Help Desk Administrator) using the generic resource-set picker | Use the **Groups** or **Apps** constraint shown for that specific role instead — not every role supports the same constraint types |
| Admin role save hangs or silently fails | Step-up authentication (passkey/MFA) was required and not completed | Complete the verification prompt in the same browser session, then retry **Save Changes** |
| Group shows people/apps but admin grant "disappeared" | You edited group assignments but navigated away before clicking **Save Changes** on the Administrator assignment page | Re-open **Admin roles > Edit group assignments**; unsaved role/resource selections are not persisted |
| Group admin can't do anything outside Finance and Accounting | Working as intended — the Help Desk Administrator grant is scoped to that one group, not the org | Add another group to the resource scope if broader delegation is actually needed |
| Integrator Free Plan user limit reached | Org is capped at 10 active users | Reuse existing lab users (as this lab does) instead of creating new ones; `STAGED` users don't count against the active limit |

## Security notes

- **Help Desk Administrator** was chosen deliberately as a low-privilege role for this demo — it can reset passwords and unlock accounts but can't change group membership, app assignments, or org-wide security policy. Don't scope a broader role (like Organization Administrator) to a group this casually in a real org.
- Scoping the admin role to a single group (`Finance and Accounting`) rather than leaving it unconstrained to "entire organization" is the actual security control here. An unconstrained standard role assignment is equivalent to a much bigger grant than most people intend.
- All three groups and their one member each are existing lab-only identities already seeded by other labs in this repo (`JasonStewart@outlook.com`, `JohnPeterson@outlook.com`, `michaelfowler@outlook.com`) — no new accounts were created, and the Integrator Free Plan's 10-user cap wasn't touched.
- Group names and descriptions, screenshots, and org identifiers are redacted/genericized before publishing. Never commit a real API token, client secret, or admin session artifact alongside lab screenshots.

## Clean up

1. **Admin roles:** `Administrators and User > Admin roles > Edit group assignments` — remove the Help Desk Administrator assignment, then **Save Changes**.
2. **Applications:** on each group's **Applications** tab, click the `×` next to the assigned app to unassign it (`Okta Workflows` from `IT Administrators & Developers` and `Administrators and User`; `Okta Workflows OAuth` from `Finance and Accounting`).
3. **People:** on each group's **People** tab, click the `×` next to the assigned user to remove them.
4. **Groups:** `Directory > Groups > [group] > Actions > Delete` for each of the three groups, if you don't want to keep them for future labs.

Removing the admin role assignment first avoids leaving a dangling delegated-admin grant pointed at a group you're about to delete.

## Skills demonstrated

- Group-based access management: group-to-application assignment as the unit of access control, not per-user assignment
- Delegated administration: granting a standard admin role to a group and constraining it to specific resources
- Reading and interpreting a group's People, Applications, and Admin roles tabs in the Okta Admin Console
- Distinguishing manual/direct group assignment from dynamic, rule-based group membership
- Safe lab hygiene: reusing existing lab identities and platform-native apps instead of creating new accounts or disturbing another lab's documented state

## Extension ideas

- **Add a group rule:** convert one of these three groups to be populated by a `profile.department` rule instead of manual assignment, and compare the two approaches side by side (see the [Lifecycle Management and Provisioning lab](Okta%20Lifecycle%20Management%20and%20Provisioning%20Lab.md) for the API-driven version)
- **Nested delegation:** add a second group scoped to `Group Membership Administrator` instead of `Help Desk Administrator`, so one team can manage who's *in* a group without being able to reset anyone's password
- **Group Push:** mirror `Finance and Accounting`'s membership into a downstream SCIM app's own group object (see `docs/group-push-notes.md` in the lifecycle lab)
- **Automate it:** reproduce Steps 1, 3-6 with the Okta API (group create, `PUT /api/v1/groups/{id}/apps/{appId}`, and the Role Assignment API) instead of the console, following the pattern in [`Okta-Automation-Powershell.md`](Okta-Automation-Powershell.md)
- **Audit it:** run `Invoke-OktaGroupAudit.ps1` from the PowerShell automation lab against this org and see these three groups show up in its findings

## References

- Okta: [About groups](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-about-groups.htm)
- Okta: [Assign applications to groups](https://help.okta.com/oie/en-us/content/topics/apps/apps-assign-group.htm)
- Okta: [Standard admin roles and resource constraints](https://help.okta.com/oie/en-us/content/topics/security/administrators-admin-comparison.htm)
- Okta: [About group rules](https://help.okta.com/oie/en-us/content/topics/users-groups-profiles/usgp-about-group-rules.htm)

---

*Lab built and verified on 2026-11-30.*
