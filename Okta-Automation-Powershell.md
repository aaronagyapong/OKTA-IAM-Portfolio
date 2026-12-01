# Okta + PowerShell

A small PowerShell + Python toolkit for day-to-day Okta admin work: bulk profile updates from a CSV, a stale-account finder, a read-only group/rule audit, and API credential rotation (SSWS and OAuth 2.0 / JWK). Everything below is real, working code in this repo - not just a description of a design - and it ships with a local mock of the relevant Okta API endpoints so you can run the whole thing end to end with no Okta org and no credentials.

| Script | What it does |
|---|---|
| [`scripts/Update-OktaUsersBulk.ps1`](scripts/Update-OktaUsersBulk.ps1) | Bulk profile / lifecycle-action changes from a CSV. `-WhatIf` dry run, only real diffs are sent, `-MaxChanges` guard aborts the whole run before any write, automatic JSON backup, `-RollbackFrom` replays a backup back onto Okta. |
| [`scripts/Get-OktaStaleAccounts.ps1`](scripts/Get-OktaStaleAccounts.ps1) | Finds users inactive for N days or never logged in. CSV + HTML report. Optional `-Action Suspend\|Deactivate` with per-user `-WhatIf`/confirmation, a `-MaxActions` guard, and `-ExcludeLogin` / `-ExcludeGroup` protection. |
| [`scripts/Invoke-OktaGroupAudit.ps1`](scripts/Invoke-OktaGroupAudit.ps1) | Read-only group inventory and ranked findings: admin-named groups, empty groups, invalid group rules, groups with no description. Falls back to per-group member counts if the org doesn't return `?expand=stats`. |
| [`scripts/Invoke-OktaTokenRotation.ps1`](scripts/Invoke-OktaTokenRotation.ps1) | `-Mode Audit` (System Log based token lifecycle events), `-Mode SwapSsws` (verify a hand-created token, then tell you the one step the public API genuinely cannot do for you), `-Mode RotateJwk` (fully automated key rotation for an OAuth service app, with a live proof-of-work check before the old key is touched). |

[`module/OktaLab.psm1`](module/OktaLab.psm1) handles auth (SSWS or OAuth 2.0 `private_key_jwt`), Link-header paging, HTTP 429 (`X-Rate-Limit-Reset`) waits, 5xx retries, and refuses to send your credential to any host other than the one you connected to.

**New to the Okta console side?** Jump to [Okta console screenshots](#okta-console-screenshots-setup-order) below.

## Requirements
* PowerShell 7.2+ (`pwsh`). The scripts will not run in Windows PowerShell 5.1.
* Python 3.9+ for the local mock - standard library only, nothing to `pip install`.

## Lab A: the local mock (do this first, risk-free)
[`lab/mock_okta.py`](lab/mock_okta.py) imitates the parts of the Okta API these scripts use: 65 users (a mix of stale, never-logged-in, suspended, and staged), 11 groups (an empty one, two admin-named ones, one with no description, one rule-managed), 3 group rules (one deliberately `INVALID`), 4 lab-only API tokens of different ages for the rotation-audit demo, and one OAuth service app with a registered signing key for the JWK-rotation demo.

```powershell
# terminal 1
python lab/mock_okta.py                       # add --rate-limit-every 9 to rehearse 429 handling
                                               # add --no-group-stats to test the audit fallback path
# terminal 2
./lab/Invoke-LabWalkthrough.ps1               # starts its own mock if you skip terminal 1; runs every script end to end, loopback only
```

Or drive it by hand:

```powershell
$env:OKTA_ORG_URL   = 'http://127.0.0.1:8777'
$env:OKTA_API_TOKEN = 'lab-token-old'
./scripts/Get-OktaStaleAccounts.ps1 -DaysInactive 90 -ExcludeLogin 'svc-*' -ExcludeGroup 'VPN-Users'
./scripts/Invoke-OktaGroupAudit.ps1 -IncludeMembers
./scripts/Invoke-OktaTokenRotation.ps1 -Mode Audit -ResolveOwners
./scripts/Update-OktaUsersBulk.ps1 -CsvPath ./data/sample-updates.csv -WhatIf
```
Reports land in `./reports/` (or `$env:OKTA_REPORT_DIR`); bulk-update backups land in `./backups/`; rotated private keys land in `./keys/` - all three are gitignored. `POST /_lab/reset` restores the seed data.

Check the mock itself any time, with no PowerShell involved: `python lab/selftest_mock.py` starts its own instance of the mock, exercises every route the scripts depend on (pagination, 429 handling, group stats and its fallback, group rules, token/key rotation endpoints, create/delete), and asserts the responses - 33 checks, all passing as of this writing.

## Lab B: your real Okta org (Integrator Free plan)
Your org `integrator-5832766.okta.com` allows **10 active users** and already uses some. [`lab/New-OktaLabEnvironment.ps1`](lab/New-OktaLabEnvironment.ps1) therefore creates at most **4 STAGED users** (`lab-user1@example.lab` ... `lab-user4@example.lab` - no emails sent, no passwords set, and STAGED users don't count against the active-user limit) and 4 `LAB-`-prefixed groups (`LAB-IT`, `LAB-Finance`, `LAB-Clinical`, `LAB-Operations`). [`lab/Remove-OktaLabEnvironment.ps1`](lab/Remove-OktaLabEnvironment.ps1) finds and removes only objects matching those naming conventions - it takes no id list, so there's no way to point it at the wrong objects by mistake.

1. Create an API token yourself: Admin Console > Security > API > Tokens > Create token. Name it `okta-ps-lab`. The token acts with *your* admin rights, so treat it like a password. Restrict it to a network zone if you can.
2. In PowerShell (use the **org** URL, not the `-admin` URL):
   ```powershell
   $env:OKTA_ORG_URL   = 'https://integrator-5832766.okta.com'
   $env:OKTA_API_TOKEN = Read-Host 'Okta token'     # or: Connect-OktaLab reads OKTA_CLIENT_ID/OKTA_PRIVATE_KEY_PATH/OKTA_KEY_ID instead if no SSWS token is set
   ./lab/New-OktaLabEnvironment.ps1 -WhatIf          # preview
   ./lab/New-OktaLabEnvironment.ps1
   ./scripts/Update-OktaUsersBulk.ps1 -CsvPath ./data/sample-updates.csv -WhatIf
   ./scripts/Invoke-OktaGroupAudit.ps1
   ./lab/Remove-OktaLabEnvironment.ps1               # removes only objects it created
   ```
3. Real-org caveat: STAGED users never sign in, so the stale report shows them as "never logged in". Use the mock for realistic stale data.
4. Keep real-tenant dry runs on: always run a bulk update or stale action with `-WhatIf` first.

## Okta console screenshots (setup order)
Captured from org `integrator-5832766` on 2026-11-30, straight from the live Admin Console - not reused stock screenshots. Names and emails in the Directory > People screenshot are blurred with a Gaussian blur over the exact table cells (script, not manual cropping). The token-creation and app-integration dialogs below were opened to show what they look like, then **cancelled** - no token and no app integration were actually created while taking them.

### Screenshot 1: Admin Console dashboard
Confirms you're signed in to the right org. The sidebar (not visible in this crop) shows the Integrator Free plan's 10-active-user limit; the Overview tile here shows 6 active users at capture time.

<img width="1456" alt="Admin Console dashboard" src="images-powershell-lab/01-dashboard.jpg" />

### Screenshot 2: Directory > People
Where the lab users appear. Names, usernames, and email addresses are blurred.

<img width="1456" alt="Directory - People" src="images-powershell-lab/02-directory-people.jpg" />

### Screenshot 3: Directory > Groups
Lab groups are prefixed `LAB-` (Lab B); the JML-Role- groups here are managed by the group rules used in the other lab in this portfolio. The teardown script only ever touches `LAB-`-prefixed groups.

<img width="1456" alt="Directory - Groups" src="images-powershell-lab/03-directory-groups.jpg" />

### Screenshot 4: Security > Networks
Optional but recommended: create an IP zone and restrict the API token to it.

<img width="1456" alt="Security - Networks" src="images-powershell-lab/04-security-networks.jpg" />

### Screenshot 5: Security > API > Tokens
Click **Create token**. (Shown here with zero tokens in the org at capture time.)

<img width="1456" alt="Security - API - Tokens" src="images-powershell-lab/05-security-api-tokens.jpg" />

### Screenshot 6: Create token dialog
Name it `okta-ps-lab` and choose your network zone. The token is shown once, so paste it straight into PowerShell. This dialog was cancelled, not submitted.

<img width="1456" alt="Create token dialog" src="images-powershell-lab/06-create-token-dialog.jpg" />

### Screenshot 7: Applications
For key rotation, start a service app with **Create App Integration**.

<img width="1456" alt="Applications" src="images-powershell-lab/07-applications.jpg" />

### Screenshot 8: Create app integration > API Services
Choose **API Services**, then **Next**. Name it `okta-ps-lab-svc`. This dialog was also cancelled, not submitted.

<img width="1456" alt="Create app integration - API Services" src="images-powershell-lab/08-create-app-integration-api-services.jpg" />

### Screenshot 9: Security > Administrators
Assign the service app an admin role on the **Admins** tab.

<img width="1456" alt="Security - Administrators" src="images-powershell-lab/09-security-administrators.jpg" />

## Token rotation, honestly
* Okta cannot create or list SSWS tokens through the public API - token management there is console/internal-API only. `-Mode SwapSsws` therefore expects *you* to create the new token in the console; it then proves the new token authenticates (`GET /api/v1/users/me`), confirms it isn't identical to the one currently configured, and tells you plainly that revoking the OLD token is a manual step - this script will not guess which token to revoke, because the API cannot enumerate them for it to check.
* `-Mode RotateJwk` is the fully automated path and is what Okta recommends for automation: an OAuth 2.0 service app using `private_key_jwt`. Setup once in the console: Applications > Create App Integration > API Services; client authentication **Public key / Private key**; grant the scopes you need and assign an admin role to the service app. Then set:
  ```powershell
  $env:OKTA_CLIENT_ID = '<client id>'; $env:OKTA_PRIVATE_KEY_PATH = './keys/svc.pem'
  $env:OKTA_KEY_ID = '<kid>'; $env:OKTA_SCOPES = 'okta.users.read okta.groups.read'
  Remove-Item Env:OKTA_API_TOKEN      # OAuth is used when no SSWS token is set
  ```
  The script generates the new RSA key pair itself, writes the private key with owner-only permissions, registers and activates the new public key on the app, proves it by minting an access token with it, and only then leaves the previous key for you to confirm and remove (the app resource doesn't expose a stable "previous key" pointer over the API, so this one step stays manual on purpose - see the script's own comments). If the new key fails verification, it is removed automatically and the old key is left untouched - this never leaves an app with zero working keys.
* `-Mode Audit` reads the System Log for `system.api_token.*` events, since the public API has no "list my SSWS tokens with last-used timestamps" endpoint either.

## Safety defaults
* Anything that changes data supports `-WhatIf`. Bulk updates abort before any write if more than `-MaxChanges` users would change; stale-account actions abort before any write if more than `-MaxActions` accounts would be actioned. Neither guard touches the CSV/HTML report, which is written either way.
* `Invoke-OktaApi` only calls the connected org's host (including paging links, which are checked again before each follow) and only allows plain HTTP for loopback.
* No secret is written to a log or report. Private keys are created with owner-only permissions (`chmod 600` on Linux/macOS) before the key material is written.

## Known limits
* `Update-OktaUsersBulk.ps1` resolves logins with one cached, client-side scan of `/api/v1/users` rather than Okta's `?search=` filter - deliberate, since not every org has the profile attributes you'd filter on search-indexed, and the local mock doesn't implement `?search=` at all. For very large orgs, swap this for a properly indexed `?search=` filter per login.
* `lastLogin` is judged client-side; very large orgs (100k+ users) should narrow with `-Status` or use System Log based reporting instead of a full user scan.
* The group audit uses `expand=stats`; if your org does not return it the script falls back to per-group member calls (slower, more rate-limit exposure) - exercise this path locally with `python lab/mock_okta.py --no-group-stats`.
* The mock follows the public API docs, not live behaviour; validate against a real org before relying on edge cases (for example how Okta orders `Link` headers, or whether `lastUpdated` on an API token reflects use).
* PowerShell itself isn't preinstalled everywhere - these scripts require 7.2+ (`pwsh`), which on Linux is simplest to get from Microsoft's package feed or the [PowerShell releases page](https://github.com/PowerShell/PowerShell/releases) directly.
