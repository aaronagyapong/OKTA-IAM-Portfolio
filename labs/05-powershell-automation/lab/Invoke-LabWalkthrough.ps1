#Requires -Version 7.2
<#
.SYNOPSIS
    Starts the local mock, points the scripts at it, runs every script
    end to end, and tears the mock down again. Loopback only - this never
    touches a real Okta org.

.DESCRIPTION
    This is the "terminal 2" half of Lab A; it assumes nothing is already
    listening on -Port (it starts its own mock_okta.py and stops it when
    done, even on failure). If you're already running
    `python lab/mock_okta.py` by hand in another terminal, use -NoSpawnMock
    and point -Port at that instance instead.

.EXAMPLE
    ./lab/Invoke-LabWalkthrough.ps1

.EXAMPLE
    # terminal 1: python lab/mock_okta.py
    ./lab/Invoke-LabWalkthrough.ps1 -NoSpawnMock
#>
[CmdletBinding()]
param(
    [int] $Port = 8777,
    [switch] $NoSpawnMock
)

$ErrorActionPreference = 'Stop'
$repoRoot = Resolve-Path "$PSScriptRoot/.."
Push-Location $repoRoot

$mockProc = $null
try {
    $env:OKTA_ORG_URL = "http://127.0.0.1:$Port"
    $env:OKTA_API_TOKEN = 'lab-token-old'

    if (-not $NoSpawnMock) {
        Write-Host "Starting mock_okta.py on port $Port ..." -ForegroundColor Cyan
        $mockLog = Join-Path ([System.IO.Path]::GetTempPath()) "okta-lab-mock-$([guid]::NewGuid()).log"
        $mockErrLog = "$mockLog.err"
        $mockProc = Start-Process -FilePath python3 -ArgumentList @('lab/mock_okta.py', '--port', $Port) -PassThru -RedirectStandardOutput $mockLog -RedirectStandardError $mockErrLog

        $up = $false
        for ($i = 0; $i -lt 30; $i++) {
            try {
                Invoke-RestMethod -Uri "http://127.0.0.1:$Port/" -TimeoutSec 1 | Out-Null
                $up = $true
                break
            }
            catch { Start-Sleep -Milliseconds 300 }
        }
        if (-not $up) { throw "mock_okta.py did not come up on port $Port within ~9s." }
        Write-Host "Mock is up." -ForegroundColor Green
    }

    Write-Host "`n=== Get-OktaStaleAccounts ===" -ForegroundColor Cyan
    & "$repoRoot/scripts/Get-OktaStaleAccounts.ps1" -DaysInactive 90 -ExcludeLogin 'svc-*' -ExcludeGroup 'VPN-Users' | Out-Null

    Write-Host "`n=== Invoke-OktaGroupAudit ===" -ForegroundColor Cyan
    & "$repoRoot/scripts/Invoke-OktaGroupAudit.ps1" -IncludeMembers | Out-Null

    Write-Host "`n=== Invoke-OktaTokenRotation -Mode Audit ===" -ForegroundColor Cyan
    & "$repoRoot/scripts/Invoke-OktaTokenRotation.ps1" -Mode Audit -ResolveOwners | Out-Null

    Write-Host "`n=== Update-OktaUsersBulk -WhatIf ===" -ForegroundColor Cyan
    & "$repoRoot/scripts/Update-OktaUsersBulk.ps1" -CsvPath "$repoRoot/data/sample-updates.csv" -WhatIf | Out-Null

    Write-Host "`nAll four scripts ran successfully against the mock. Reports are in ./reports." -ForegroundColor Green
}
finally {
    if ($mockProc -and -not $mockProc.HasExited) {
        Write-Host "Stopping mock_okta.py (pid $($mockProc.Id)) ..." -ForegroundColor Cyan
        Stop-Process -Id $mockProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($mockLog) { Remove-Item $mockLog, $mockErrLog -ErrorAction SilentlyContinue }
    Pop-Location
}
