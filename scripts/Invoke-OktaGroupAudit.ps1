#Requires -Version 7.2
<#
.SYNOPSIS
    Read-only Okta group inventory and ranked findings.

.DESCRIPTION
    Lists every group, tries ?expand=stats for member/app counts, and falls
    back to a per-group /users call (slower, more rate-limit exposure) if
    the org - or the local mock run with --no-group-stats - doesn't return
    stats. Flags, in order of severity:
      1. Groups whose name suggests admin rights (contains "admin")
      2. Empty groups (0 members)
      3. Group rules with status INVALID
      4. Groups with no description
    This script makes no writes. It is safe to run against production.

.PARAMETER IncludeMembers
    Also resolve and print each group's member logins (extra API calls).

.EXAMPLE
    ./scripts/Invoke-OktaGroupAudit.ps1 -IncludeMembers
#>
[CmdletBinding()]
param(
    [switch] $IncludeMembers
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force

$conn = Connect-OktaLab

Write-LabLog -Message "Fetching groups ..."
$groups = Invoke-OktaApi -Connection $conn -Path '/api/v1/groups?limit=200&expand=stats' -FollowPages

$usedFallback = $false
$enriched = foreach ($g in $groups) {
    $memberCount = $null
    $appCount = $null
    if ($g.PSObject.Properties.Name -contains '_embedded' -and $g._embedded.stats) {
        $memberCount = $g._embedded.stats.usersCount
        $appCount = $g._embedded.stats.appsCount
    }
    else {
        $usedFallback = $true
        $members = Invoke-OktaApi -Connection $conn -Path "/api/v1/groups/$($g.id)/users?limit=200" -FollowPages
        $memberCount = $members.Count
        $appCount = $null  # not derivable without an additional per-group apps call
    }

    [pscustomobject]@{
        Id          = $g.id
        Name        = $g.profile.name
        Description = $g.profile.description
        Type        = $g.type
        MemberCount = $memberCount
        AppCount    = $appCount
        Members     = if ($IncludeMembers) {
            (Invoke-OktaApi -Connection $conn -Path "/api/v1/groups/$($g.id)/users?limit=200" -FollowPages |
                ForEach-Object { $_.profile.login }) -join ', '
        } else { $null }
    }
}

if ($usedFallback) {
    Write-LabLog -Level Warn -Message "Org did not return ?expand=stats for every group - used per-group fallback (slower)."
}

# --- findings, ranked -------------------------------------------------------
$findings = [System.Collections.Generic.List[pscustomobject]]::new()

foreach ($g in $enriched) {
    if ($g.Name -match '(?i)admin') {
        $findings.Add([pscustomobject]@{ Severity = 1; Group = $g.Name; Finding = 'Name suggests admin-role group - verify membership is tightly controlled.' })
    }
}
foreach ($g in $enriched) {
    if ($g.MemberCount -eq 0) {
        $findings.Add([pscustomobject]@{ Severity = 2; Group = $g.Name; Finding = 'Empty group (0 members) - candidate for cleanup.' })
    }
}

Write-LabLog -Message "Fetching group rules ..."
$rules = Invoke-OktaApi -Connection $conn -Path '/api/v1/groups/rules' -FollowPages
foreach ($r in $rules) {
    if ($r.status -eq 'INVALID') {
        $findings.Add([pscustomobject]@{ Severity = 3; Group = $r.name; Finding = 'Group rule status is INVALID - likely references a deleted group or attribute.' })
    }
}

foreach ($g in $enriched) {
    if ([string]::IsNullOrWhiteSpace($g.Description)) {
        $findings.Add([pscustomobject]@{ Severity = 4; Group = $g.Name; Finding = 'No description set.' })
    }
}

$findings = $findings | Sort-Object Severity

Write-LabLog -Message "$($enriched.Count) group(s), $($rules.Count) rule(s), $($findings.Count) finding(s)."

if (-not (Test-Path './reports')) { New-Item -ItemType Directory -Path './reports' -Force | Out-Null }
$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$findings | Export-Csv -Path "./reports/group-audit-findings-$stamp.csv" -NoTypeInformation
$enriched | Export-Csv -Path "./reports/group-audit-inventory-$stamp.csv" -NoTypeInformation

[pscustomobject]@{ Groups = $enriched; Rules = $rules; Findings = $findings }
