# Group Push vs. Group Rules -- what's actually what

These two get conflated a lot in interviews, so here's the real distinction
this lab draws:

| | Group Rules (dynamic entitlement) | Group Push |
|---|---|---|
| What it does | Assigns **Okta users** to an **Okta group** automatically, based on a profile attribute expression | Takes membership of an **Okta group** and mirrors it into a **matching group inside a downstream app** (AD, a SAML/SCIM app, etc.) |
| Direction | Okta attribute -> Okta group | Okta group -> app group |
| Built with | `POST /api/v1/groups/rules` (`scripts/setup_group_rules.py` in this lab) | Per-app config in Admin Console (**Applications > [app] > Push Groups**), or the app-group assignment APIs once an app supports it |
| Terraform support | Yes -- `okta_group_rule` | No general-purpose resource; it's app-specific (e.g. `okta_app_group_assignment` approximates the *result*, not the push mechanism) |
| Works with any app? | N/A -- this is Okta-internal | No -- only apps that expose "Push Groups" (Okta's AD/LDAP agents, and a subset of OIN apps). A generic custom SCIM app (like `scim-app/` in this lab) does **not** get a Push Groups tab -- it receives membership instead through SCIM Group `PATCH` operations issued by Okta's own SCIM provisioning engine |

## Why this lab doesn't fake a "Push Groups" API call

Being accurate here is the point of a portfolio piece: claiming to automate
Group Push via API would be wrong and would not survive a technical
interview follow-up question. What *is* real and *is* demonstrated in this
lab:

1. **Group Rules** (dynamic entitlement) -- fully automated, API-driven,
   see `scripts/setup_group_rules.py`.
2. **SCIM group membership sync** -- the mechanism a custom app actually
   receives group changes through, when it's SCIM-capable. See the
   `PATCH /scim/v2/Groups/<id>` handler in `scim-app/scim_server.py` and
   the membership delta format (`op: add` / `op: remove`) Okta sends.
3. **True Group Push (console feature)** -- documented here as a manual
   walkthrough, because that's how it's actually configured in Okta today:

### Manual steps (real org, OIN app that supports Push Groups)
1. Admin Console -> **Applications -> Applications** -> open the target app.
2. **Push Groups** tab -> **Push Groups** -> **Find groups by name**.
3. Select the Okta group (e.g. one created by `setup_group_rules.py`).
4. Choose **Push now and future changes** vs **Push now**.
5. Okta creates (or links to) a matching group in the app and keeps
   membership in sync going forward; check **Push Groups > status** for
   sync results and errors.

If asked in an interview "have you automated Group Push end to end,"
the honest and correct answer is: group *membership* (via rules) is fully
automated; the push *mechanism* itself is a console-configured, per-app
feature with no general API, and the underlying sync for custom SCIM apps
happens through standard SCIM group PATCH calls, which this lab does show
working end to end.
