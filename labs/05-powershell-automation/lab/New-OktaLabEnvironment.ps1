#Requires -Version 7.2
<#
.SYNOPSIS
    Creates a small, clearly-tagged lab environment in a real Okta org:
    up to 4 STAGED users and 4 LAB- prefixed groups.

.DESCRIPTION
    Built for the Integrator Free plan's 10-active-user ceiling: users are
    created with activate=false, so they land in STAGED status and never
    count against the active-user quota, never receive an activation email,
    and never get a password. Every object this script creates is
    identifiable by a fixed naming convention so Remove-OktaLabEnvironment.ps1
    can find and remove exactly what this script made, nothing else:
      - users:  login starting with "lab-user" (e.g. lab-user1@example.lab)
      - groups: name starting with "LAB-"

    Run with -WhatIf first. This script refuses to run against a host that
    isn't your configured org (enforced inside Invoke-OktaApi), and it never
    touches anything that doesn't match its own naming convention.

.PARAMETER Count
    How many lab users and lab groups to create (same number of each).
    Default 4, matching the doc's Lab B walkthrough.

.PARAMETER EmailDomain
    Domain used for the synthetic lab user logins/emails. Default
    example.lab - deliberately not a real, resolvable domain.

.EXAMPLE
    $env:OKTA_ORG_URL = 'https://integrator-5832766.okta.com'
    $env:OKTA_API_TOKEN = Read-Host 'Okta token'
    ./lab/New-OktaLabEnvironment.ps1 -WhatIf
    ./lab/New-OktaLabEnvironment.ps1
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateRange(1, 4)] [int] $Count = 4,
    [string] $EmailDomain = 'example.lab'
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force
$conn = Connect-OktaLab

Write-LabLog -Message "Checking current active user count against the org's plan limit ..."
$existing = Invoke-OktaApi -Connection $conn -Path '/api/v1/users?limit=200' -FollowPages
$activeCount = ($existing | Where-Object { $_.status -eq 'ACTIVE' }).Count
Write-LabLog -Message "$activeCount active user(s) currently in the org. STAGED lab users created here do not count against this."

$createdUsers = [System.Collections.Generic.List[pscustomobject]]::new()
for ($i = 1; $i -le $Count; $i++) {
    $login = "lab-user$i@$EmailDomain"
    $already = $existing | Where-Object { $_.profile.login -eq $login }
    if ($already) {
        Write-LabLog -Level Warn -Message "$login already exists (id $($already.id)) - skipping creation."
        $createdUsers.Add($already)
        continue
    }
    if ($PSCmdlet.ShouldProcess($login, 'Create STAGED lab user')) {
        $body = @{
            profile = @{
                login     = $login
                email     = $login
                firstName = 'Lab'
                lastName  = "User$i"
            }
        }
        $user = Invoke-OktaApi -Connection $conn -Method POST -Path '/api/v1/users?activate=false' -Body $body
        Write-LabLog -Message "Created $login (status $($user.status))"
        $createdUsers.Add($user)
    }
}

$groupNames = @('LAB-IT', 'LAB-Finance', 'LAB-Clinical', 'LAB-Operations')[0..($Count - 1)]
$createdGroups = [System.Collections.Generic.List[pscustomobject]]::new()
$existingGroups = Invoke-OktaApi -Connection $conn -Path '/api/v1/groups?limit=200' -FollowPages
foreach ($name in $groupNames) {
    $already = $existingGroups | Where-Object { $_.profile.name -eq $name }
    if ($already) {
        Write-LabLog -Level Warn -Message "Group '$name' already exists (id $($already.id)) - skipping creation."
        $createdGroups.Add($already)
        continue
    }
    if ($PSCmdlet.ShouldProcess($name, 'Create lab group')) {
        $body = @{ profile = @{ name = $name; description = 'Created by New-OktaLabEnvironment.ps1 - safe to remove with Remove-OktaLabEnvironment.ps1' } }
        $group = Invoke-OktaApi -Connection $conn -Method POST -Path '/api/v1/groups' -Body $body
        Write-LabLog -Message "Created group $name"
        $createdGroups.Add($group)
    }
}

Write-LabLog -Message "Done. Tear down with ./lab/Remove-OktaLabEnvironment.ps1 when finished."
[pscustomobject]@{ Users = $createdUsers; Groups = $createdGroups }
