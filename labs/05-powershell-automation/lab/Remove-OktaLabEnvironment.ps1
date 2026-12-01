#Requires -Version 7.2
<#
.SYNOPSIS
    Removes only the objects New-OktaLabEnvironment.ps1 created: users whose
    login starts with "lab-user", and groups whose name starts with "LAB-".

.DESCRIPTION
    Matches purely by naming convention, on purpose - it never takes an id
    list as input, so there is no way to accidentally point it at production
    objects by passing the wrong ids. If your org has unrelated users or
    groups that happen to start with those prefixes, rename this script's
    convention (or theirs) before running it for real.

    Users are deactivated before being deleted (Okta requires a user to be
    DEPROVISIONED, or already STAGED/PROVISIONED, before DELETE will remove
    it outright); groups are deleted directly.

.EXAMPLE
    ./lab/Remove-OktaLabEnvironment.ps1 -WhatIf
    ./lab/Remove-OktaLabEnvironment.ps1
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string] $UserLoginPrefix = 'lab-user',
    [string] $GroupNamePrefix = 'LAB-'
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force
$conn = Connect-OktaLab

Write-LabLog -Message "Finding lab users (login starts with '$UserLoginPrefix') ..."
$allUsers = Invoke-OktaApi -Connection $conn -Path '/api/v1/users?limit=200' -FollowPages
$labUsers = $allUsers | Where-Object { $_.profile.login -like "$UserLoginPrefix*" }
Write-LabLog -Message "$($labUsers.Count) lab user(s) matched."

foreach ($u in $labUsers) {
    if ($PSCmdlet.ShouldProcess($u.profile.login, 'Deactivate + delete')) {
        try {
            if ($u.status -ne 'DEPROVISIONED') {
                Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/users/$($u.id)/lifecycle/deactivate" | Out-Null
            }
            Invoke-OktaApi -Connection $conn -Method DELETE -Path "/api/v1/users/$($u.id)" | Out-Null
            Write-LabLog -Message "Removed $($u.profile.login)"
        }
        catch {
            Write-LabLog -Level Error -Message "Failed to remove $($u.profile.login): $_"
        }
    }
}

Write-LabLog -Message "Finding lab groups (name starts with '$GroupNamePrefix') ..."
$allGroups = Invoke-OktaApi -Connection $conn -Path '/api/v1/groups?limit=200' -FollowPages
$labGroups = $allGroups | Where-Object { $_.profile.name -like "$GroupNamePrefix*" }
Write-LabLog -Message "$($labGroups.Count) lab group(s) matched."

foreach ($g in $labGroups) {
    if ($PSCmdlet.ShouldProcess($g.profile.name, 'Delete group')) {
        try {
            Invoke-OktaApi -Connection $conn -Method DELETE -Path "/api/v1/groups/$($g.id)" | Out-Null
            Write-LabLog -Message "Removed group $($g.profile.name)"
        }
        catch {
            Write-LabLog -Level Error -Message "Failed to remove group $($g.profile.name): $_"
        }
    }
}

Write-LabLog -Message "Teardown complete: $($labUsers.Count) user(s), $($labGroups.Count) group(s)."
