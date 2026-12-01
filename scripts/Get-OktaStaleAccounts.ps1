#Requires -Version 7.2
<#
.SYNOPSIS
    Finds Okta users who are inactive for N days or who have never logged in,
    and optionally suspends or deactivates them.

.DESCRIPTION
    Pages through /api/v1/users via Invoke-OktaApi, computes staleness from
    lastLogin (falling back to `created` for users who have never signed in),
    applies -ExcludeLogin / -ExcludeGroup protections, and writes a CSV + a
    plain HTML report. With -Action, each matched user is suspended or
    deactivated one at a time with -WhatIf / confirmation support
    (SupportsShouldProcess) - this script never bulk-mutates without you
    seeing what it's about to touch first.

.PARAMETER DaysInactive
    Users whose lastLogin (or, if they've never logged in, whose `created`
    date) is older than this many days are considered stale. Default 90.

.PARAMETER ExcludeLogin
    One or more wildcard patterns matched against profile.login. Typical use:
    -ExcludeLogin 'svc-*' to protect service accounts.

.PARAMETER ExcludeGroup
    One or more Okta group names. Members of any of these groups are
    excluded from the stale list even if they match -DaysInactive.

.PARAMETER Action
    Suspend or Deactivate. If omitted, this script is report-only.

.PARAMETER MaxActions
    Only used with -Action. If more than this many accounts would be
    actioned, the run aborts before touching anything (same philosophy as
    -MaxChanges in Update-OktaUsersBulk.ps1 - a widened -DaysInactive filter
    or an org-wide outage should never turn into a silent mass-suspend).
    Default 10.

.PARAMETER ReportDir
    Where to write the CSV/HTML report. Defaults to $env:OKTA_REPORT_DIR or
    ./reports.

.EXAMPLE
    $env:OKTA_ORG_URL = 'http://127.0.0.1:8777'; $env:OKTA_API_TOKEN = 'lab-token-old'
    ./scripts/Get-OktaStaleAccounts.ps1 -DaysInactive 90 -ExcludeLogin 'svc-*' -ExcludeGroup 'Break-Glass'
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [int] $DaysInactive = 90,
    [string[]] $ExcludeLogin = @(),
    [string[]] $ExcludeGroup = @(),
    [ValidateSet('Suspend', 'Deactivate')] [string] $Action,
    [int] $MaxActions = 10,
    [string] $ReportDir = $(if ($env:OKTA_REPORT_DIR) { $env:OKTA_REPORT_DIR } else { './reports' })
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force

$conn = Connect-OktaLab
$cutoff = (Get-Date).ToUniversalTime().AddDays(-$DaysInactive)

Write-LabLog -Message "Fetching users ..."
$users = Invoke-OktaApi -Connection $conn -Path '/api/v1/users?limit=200' -FollowPages

# --- build the exclude-by-group membership set, if any -----------------------
$excludedUserIds = [System.Collections.Generic.HashSet[string]]::new()
if ($ExcludeGroup.Count -gt 0) {
    $allGroups = Invoke-OktaApi -Connection $conn -Path '/api/v1/groups?limit=200' -FollowPages
    foreach ($groupName in $ExcludeGroup) {
        $match = $allGroups | Where-Object { $_.profile.name -eq $groupName } | Select-Object -First 1
        if (-not $match) {
            Write-LabLog -Level Warn -Message "ExcludeGroup '$groupName' not found - skipping."
            continue
        }
        $members = Invoke-OktaApi -Connection $conn -Path "/api/v1/groups/$($match.id)/users?limit=200" -FollowPages
        foreach ($m in $members) { [void]$excludedUserIds.Add($m.id) }
    }
}

# --- compute staleness ---------------------------------------------------------
$stale = foreach ($u in $users) {
    if ($excludedUserIds.Contains($u.id)) { continue }

    $login = $u.profile.login
    $excludedByLogin = $false
    foreach ($pattern in $ExcludeLogin) {
        if ($login -like $pattern) { $excludedByLogin = $true; break }
    }
    if ($excludedByLogin) { continue }

    if ($u.status -in @('DEPROVISIONED')) { continue }  # already gone, nothing to do

    $referenceDate = if ($u.lastLogin) { [DateTime]$u.lastLogin } else { [DateTime]$u.created }
    $neverLoggedIn = -not $u.lastLogin

    if ($referenceDate -lt $cutoff) {
        [pscustomobject]@{
            Id            = $u.id
            Login         = $login
            Status        = $u.status
            LastLogin     = $u.lastLogin
            NeverLoggedIn = $neverLoggedIn
            DaysStale     = [Math]::Round(((Get-Date).ToUniversalTime() - $referenceDate).TotalDays)
        }
    }
}

$stale = $stale | Sort-Object DaysStale -Descending
Write-LabLog -Message "$($stale.Count) stale account(s) found out of $($users.Count) total (threshold: $DaysInactive days)."

# --- write reports -------------------------------------------------------------
if (-not (Test-Path $ReportDir)) { New-Item -ItemType Directory -Path $ReportDir -Force | Out-Null }
$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$csvPath = Join-Path $ReportDir "stale-accounts-$stamp.csv"
$htmlPath = Join-Path $ReportDir "stale-accounts-$stamp.html"

$stale | Export-Csv -Path $csvPath -NoTypeInformation
$rows = ($stale | ForEach-Object {
    "<tr><td>$($_.Login)</td><td>$($_.Status)</td><td>$($_.LastLogin)</td><td>$($_.NeverLoggedIn)</td><td>$($_.DaysStale)</td></tr>"
}) -join "`n"
@"
<html><head><title>Okta stale accounts - $stamp</title></head>
<body>
<h1>Stale accounts (older than $DaysInactive days)</h1>
<p>Generated $stamp against $($conn.Host). $($stale.Count) of $($users.Count) users matched.</p>
<table border="1" cellpadding="4" cellspacing="0">
<tr><th>Login</th><th>Status</th><th>Last login</th><th>Never logged in</th><th>Days stale</th></tr>
$rows
</table>
</body></html>
"@ | Out-File -FilePath $htmlPath -Encoding utf8

Write-LabLog -Message "Wrote $csvPath and $htmlPath"

# --- optional action -------------------------------------------------------------
if ($Action) {
    if ($stale.Count -gt $MaxActions) {
        throw "Refusing to $Action anything: $($stale.Count) matched accounts exceeds -MaxActions $MaxActions. The report above was still written - review it, then either narrow -DaysInactive/-ExcludeLogin/-ExcludeGroup or re-run with a higher -MaxActions."
    }
    $lifecycleAction = $Action.ToLower()  # 'suspend' or 'deactivate'
    foreach ($u in $stale) {
        $target = "user $($u.Login) ($($u.DaysStale) days stale)"
        if ($PSCmdlet.ShouldProcess($target, $Action)) {
            try {
                Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/users/$($u.Id)/lifecycle/$lifecycleAction" | Out-Null
                Write-LabLog -Message "$Action`d $($u.Login)"
            }
            catch {
                Write-LabLog -Level Error -Message "Failed to $Action $($u.Login): $_"
            }
        }
    }
}

$stale
