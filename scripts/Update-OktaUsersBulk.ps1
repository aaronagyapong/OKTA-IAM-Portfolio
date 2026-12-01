#Requires -Version 7.2
<#
.SYNOPSIS
    Applies bulk profile / lifecycle-action changes to Okta users from a CSV.

.DESCRIPTION
    Reads a CSV with (at minimum) a `login` column plus any profile fields
    to change (e.g. `department`, `title`) and/or an `action` column
    (suspend|activate|deactivate). For each row it:
      1. Looks up the current user by login.
      2. Diffs the requested profile fields against the current profile -
         logins with no actual diff and no action are skipped, so re-running
         the same CSV twice is a no-op the second time.
      3. Stages the change. If more than -MaxChanges rows would change,
         the ENTIRE run aborts before any write (see Known limits in the
         doc for why this matters more than it sounds like it should).
      4. Writes a timestamped JSON backup of every user's pre-change
         profile to ./backups/ before touching anything.
      5. Applies the change via POST /api/v1/users/{id} (partial profile
         update), or the matching lifecycle endpoint for -action.
    Every write is gated by -WhatIf / ShouldProcess.

.PARAMETER CsvPath
    CSV with a `login` column and any of: profile fields to set, or an
    `action` column (suspend|activate|deactivate).

.PARAMETER MaxChanges
    Abort the whole run (no writes at all) if more rows than this would
    actually change something. Default 25.

.PARAMETER RollbackFrom
    Path to a backup JSON previously written by this script. Replays the
    original profile values back onto each user in that file.

.EXAMPLE
    ./scripts/Update-OktaUsersBulk.ps1 -CsvPath ./data/sample-updates.csv -WhatIf

.EXAMPLE
    ./scripts/Update-OktaUsersBulk.ps1 -RollbackFrom ./backups/bulk-backup-20261130-220000.json
#>
[CmdletBinding(SupportsShouldProcess, DefaultParameterSetName = 'Apply')]
param(
    [Parameter(ParameterSetName = 'Apply', Mandatory)] [string] $CsvPath,
    [Parameter(ParameterSetName = 'Apply')] [int] $MaxChanges = 25,
    [Parameter(ParameterSetName = 'Rollback', Mandatory)] [string] $RollbackFrom
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force
$conn = Connect-OktaLab

if (-not (Test-Path './backups')) { New-Item -ItemType Directory -Path './backups' -Force | Out-Null }

if ($PSCmdlet.ParameterSetName -eq 'Rollback') {
    $backup = Get-Content -Raw -Path $RollbackFrom | ConvertFrom-Json
    Write-LabLog -Message "Rolling back $($backup.Count) user(s) from $RollbackFrom"
    foreach ($entry in $backup) {
        if ($PSCmdlet.ShouldProcess($entry.login, 'Restore pre-change profile')) {
            Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/users/$($entry.id)" -Body @{ profile = $entry.profile } | Out-Null
            Write-LabLog -Message "Restored $($entry.login)"
        }
    }
    return
}

if (-not (Test-Path $CsvPath)) { throw "CSV not found: $CsvPath" }
$rows = Import-Csv -Path $CsvPath
$knownActions = @('suspend', 'activate', 'deactivate')
$profileColumns = $rows[0].PSObject.Properties.Name | Where-Object { $_ -notin @('login', 'action') }

Write-LabLog -Message "Loaded $($rows.Count) row(s) from $CsvPath. Profile columns: $($profileColumns -join ', ')"

# --- resolve + diff each row before writing anything --------------------------
# NOTE: this does one full, cached scan of /api/v1/users and filters client-side
# rather than relying on Okta's ?search= query filter. That's deliberate: the
# local mock doesn't implement ?search at all (it would silently return an
# unrelated user for `limit=1`), and real orgs vary in which profile attributes
# are search-indexed. For very large orgs, swap this for a properly indexed
# ?search= filter per login instead of a full scan - see Known limits.
$allUsers = Invoke-OktaApi -Connection $conn -Path '/api/v1/users?limit=200' -FollowPages

$plan = [System.Collections.Generic.List[pscustomobject]]::new()
foreach ($row in $rows) {
    $user = $allUsers | Where-Object { $_.profile.login -eq $row.login } | Select-Object -First 1
    if (-not $user) {
        Write-LabLog -Level Warn -Message "No user found for login '$($row.login)' - skipping."
        continue
    }

    $diff = @{}
    foreach ($col in $profileColumns) {
        $newVal = $row.$col
        if ([string]::IsNullOrEmpty($newVal)) { continue }
        $curVal = $user.profile.$col
        if ($curVal -ne $newVal) { $diff[$col] = $newVal }
    }

    $action = $row.action
    if ($action -and $action -notin $knownActions) {
        Write-LabLog -Level Warn -Message "Unknown action '$action' for $($row.login) - ignoring action, keeping any profile diff."
        $action = $null
    }

    if ($diff.Count -eq 0 -and -not $action) {
        continue  # nothing to do for this row - re-running the CSV is a no-op
    }

    $plan.Add([pscustomobject]@{
        Id      = $user.id
        Login   = $user.profile.login
        Diff    = $diff
        Action  = $action
        Before  = $user.profile
    })
}

Write-LabLog -Message "$($plan.Count) of $($rows.Count) row(s) actually change something."

if ($plan.Count -gt $MaxChanges) {
    throw "Refusing to continue: $($plan.Count) planned changes exceeds -MaxChanges $MaxChanges. Nothing was written. Re-run with a higher -MaxChanges once you've reviewed the plan, or split the CSV."
}

if ($plan.Count -eq 0) {
    Write-LabLog -Message "Nothing to do."
    return
}

# --- backup before any write ---------------------------------------------------
$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$backupPath = "./backups/bulk-backup-$stamp.json"
$plan | ForEach-Object { [pscustomobject]@{ id = $_.Id; login = $_.Login; profile = $_.Before } } |
    ConvertTo-Json -Depth 10 | Out-File -FilePath $backupPath -Encoding utf8
Write-LabLog -Message "Backed up pre-change profiles to $backupPath"

# --- apply -----------------------------------------------------------------------
foreach ($item in $plan) {
    $summary = @()
    if ($item.Diff.Count -gt 0) { $summary += ($item.Diff.Keys | ForEach-Object { "$_=$($item.Diff[$_])" }) -join ',' }
    if ($item.Action) { $summary += "action=$($item.Action)" }
    $target = "$($item.Login) ($($summary -join '; '))"

    if ($PSCmdlet.ShouldProcess($target, 'Apply Okta update')) {
        try {
            if ($item.Diff.Count -gt 0) {
                Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/users/$($item.Id)" -Body @{ profile = $item.Diff } | Out-Null
            }
            if ($item.Action) {
                Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/users/$($item.Id)/lifecycle/$($item.Action)" | Out-Null
            }
            Write-LabLog -Message "Updated $($item.Login)"
        }
        catch {
            Write-LabLog -Level Error -Message "Failed to update $($item.Login): $_"
        }
    }
}

Write-LabLog -Message "Done. To undo this run: ./scripts/Update-OktaUsersBulk.ps1 -RollbackFrom $backupPath"
