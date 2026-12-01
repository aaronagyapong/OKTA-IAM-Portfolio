# Okta Lifecycle Management & Provisioning Lab -- Quickstart

> For the full walkthrough with architecture diagram and annotated output, see [`README.md`](README.md). This page is the condensed command reference.

Hands-on automation for three pieces of IAM lifecycle work that build on top
of [Joiner-Mover-Leaver automation](https://github.com/aaronagyapong/OKTA-JML-AUTOMATION):

| Area | What's demonstrated | Script |
|---|---|---|
| Dynamic entitlement assignment | A group rule that auto-assigns users to a group from a profile attribute, no manual group add | `scripts/setup_group_rules.py` |
| SCIM provisioning to a downstream app | A real SCIM 2.0 app (`scim-app/`) receiving user create + deactivate calls in the exact wire format Okta's provisioning engine sends | `scripts/scim_push_demo.py` |
| Deprovisioning edge cases | The actual difference between `SUSPENDED`, `DEACTIVATED`, and `DELETED` -- including Okta's refusal to delete a non-deactivated user | `scripts/deprovisioning_lifecycle.py` |

Group Push (the console feature that mirrors an Okta group into a
downstream app's own group) is covered too, but as documentation rather
than a faked API call -- see [`docs/group-push-notes.md`](docs/group-push-notes.md)
for why, and what *is* real and automatable versus what's a console-only,
per-app feature.

## Requirements
* Python 3.9+
* `pip install -r requirements.txt` (Flask + requests)

## Lab A: local mock, zero Okta account needed (do this first)
Everything in this lab runs against a small local mock of the Okta APIs it
touches (`mock/mock_okta.py`) and a real, working SCIM 2.0 downstream app
(`scim-app/scim_server.py`) -- so you can see every demo run end to end
with nothing to sign up for.

```bash
pip install -r requirements.txt
./run_lab_a.sh
```

That single script starts both local servers, runs all three demos in
order, prints exactly what each API call did, and tears everything down
when it's finished. Sample output:

```
1/3  Dynamic group rule -> 3 seeded Engineering users matched and assigned
2/3  SCIM provisioning  -> user created in the downstream app, then PATCHed to active=false on deactivate
3/3  Deprovisioning     -> DELETE on an ACTIVE user is refused; suspend/unsuspend/deactivate/delete all verified
```

Or drive the pieces by hand, in separate terminals:
```bash
# terminal 1
python3 mock/mock_okta.py --seed-stale 6

# terminal 2
SCIM_BEARER_TOKEN=lab-scim-secret python3 scim-app/scim_server.py

# terminal 3
export OKTA_ORG_URL=http://127.0.0.1:8778
export OKTA_API_TOKEN=lab-mock-token
export SCIM_APP_URL=http://127.0.0.1:8779/scim/v2
export SCIM_BEARER_TOKEN=lab-scim-secret

python3 scripts/setup_group_rules.py --department Engineering --group "LAB-Engineering-Apps"
python3 scripts/scim_push_demo.py
python3 scripts/deprovisioning_lifecycle.py --first Jane --last Doe --department Finance
```

## Lab B: your real Okta Developer org
Once you have a free [Okta Developer Edition](https://developer.okta.com/signup/)
org:

1. **Create an API token.** Admin Console (`https://<org>-admin.okta.com`)
   -> **Security > API > Tokens > Create token**. Name it `lifecycle-lab`.
   This token carries your admin rights -- treat it like a password, and
   only ever put it in an environment variable, never in a file you commit.
2. **Point the scripts at your org:**
   ```bash
   export OKTA_ORG_URL=https://dev-xxxxxxx.okta.com      # the org URL, not the -admin one
   export OKTA_API_TOKEN=<paste the token>
   ```
3. **Group rules work as-is against the real org:**
   ```bash
   python3 scripts/setup_group_rules.py --department Engineering --group "Engineering-Apps"
   ```
4. **Deprovisioning works as-is too** -- it will create, suspend, unsuspend,
   deactivate, and delete a real (harmless, lab-only) user in your org:
   ```bash
   python3 scripts/deprovisioning_lifecycle.py --first Lab --last Leaver --department Finance
   ```
5. **SCIM provisioning needs one extra step**, because Okta's provisioning
   engine has to reach your SCIM app over the public internet:
   - Install **SCIM 2.0 Test App (OAuth Bearer Token)** from
     **Applications > Browse App Catalog**.
   - Run `scim-app/scim_server.py` somewhere reachable (quickest option
     for a lab: `ngrok http 8779`).
   - Either finish setup in the console (**Provisioning > Configure API
     Integration**, paste the ngrok URL + `SCIM_BEARER_TOKEN`), or do it
     from the API:
     ```bash
     python3 scripts/create_scim_app_connection.py \
         --app-id <app id from the app's URL> \
         --base-url https://<your-ngrok-id>.ngrok-free.app/scim/v2 \
         --token lab-scim-secret
     ```
   - Assign a user to the app in Okta; watch it land in
     `scim-app`'s in-memory store at `GET /_lab/dump`.

## Repo layout
```
labs/04-lifecycle-provisioning/
├── README.md                      # full walkthrough (architecture diagram, step-by-step output)
├── QUICKSTART.md                  # this file
├── mock/mock_okta.py              # local stand-in for the Okta Users/Groups/Rules APIs
├── scim-app/scim_server.py        # the "custom downstream app" being provisioned into
├── scripts/
│   ├── okta_client.py             # shared auth + retry/backoff client, used by every script
│   ├── setup_group_rules.py       # dynamic entitlement assignment
│   ├── scim_push_demo.py          # SCIM provisioning create + deactivate, end to end
│   ├── deprovisioning_lifecycle.py# suspend vs deactivate vs delete, with guardrails proven
│   └── create_scim_app_connection.py  # Lab B: wire a real Okta app's SCIM connection via API
├── docs/group-push-notes.md       # Group Rules vs. Group Push, honestly
└── run_lab_a.sh                   # one command, Lab A end to end
```

## Safety notes
* `okta_client.py` only ever reads the token from the environment -- it is
  never written to a file in this repo.
* `deprovisioning_lifecycle.py` creates its own throwaway lab user before
  touching any lifecycle state; it never takes a `--user-id` for an
  existing account, on purpose.
* Flask's dev server is fine for this lab; it is not meant to be exposed
  beyond `ngrok` for a short-lived demo.

## Skills demonstrated
* Dynamic group rules / attribute-based entitlement assignment (Okta API)
* SCIM 2.0 provisioning protocol, both sides of the wire (create, PATCH,
  deprovision) -- useful even when the "downstream app" is somebody else's
  SaaS product you don't control
* Okta user lifecycle state machine: `STAGED -> ACTIVE -> SUSPENDED` /
  `DEACTIVATED -> DELETED`, and the guardrails Okta enforces between them
* Group Push vs. group rules -- what's API-automatable and what's a
  console-configured, per-app feature, and why that distinction matters
* Python API client design: auth, pagination-ready structure, 429/5xx
  backoff, environment-based secrets
