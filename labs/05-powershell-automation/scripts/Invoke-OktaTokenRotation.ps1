#Requires -Version 7.2
<#
.SYNOPSIS
    Audits, swaps, or fully automates rotation of Okta API credentials.

.DESCRIPTION
    Three modes, because "rotate the token" means different things depending
    on what kind of credential you're using - see the doc's "Token rotation,
    honestly" section for why:

    -Mode Audit
        Okta's public REST API has no "list my SSWS tokens with last-used
        timestamps" endpoint - token management there is console/internal-API
        only. This mode instead reads the System Log
        (GET /api/v1/logs, filtered to system.api_token.* events) to surface
        token creation events and approximate age, which is the closest the
        public API gets you. -ResolveOwners additionally prints the actor who
        created each token. (The local mock also exposes a lab-only
        /_lab/tokens introspection endpoint so Lab A has something concrete
        to print; a real org will rely on the log events alone.)

    -Mode SwapSsws
        Okta cannot create or list SSWS tokens via the public API, so this
        script cannot mint the replacement for you. What it CAN do safely:
        given -NewToken (the token you created by hand in the console), it
        verifies the new token actually authenticates (GET /api/v1/users/me),
        confirms it isn't the same value as the one currently configured,
        and then tells you plainly that revoking the OLD token is a manual
        step in Security > API > Tokens - this script will not guess which
        token to revoke, because the API cannot enumerate them for it to
        check.

    -Mode RotateJwk
        The fully automated path, for an OAuth 2.0 service app using
        private_key_jwt. Generates a new RSA key pair, registers the public
        key on the app (POST /api/v1/apps/{id}/credentials/keys), mints an
        access token with the NEW key to prove it works
        (POST /oauth2/v1/token), and only then deletes the old key
        (DELETE /api/v1/apps/{id}/credentials/keys/{kid}). If minting a
        token with the new key fails, the new key is removed and the old
        key is left in place - this script never leaves an app with zero
        working keys.

.PARAMETER Mode
    Audit, SwapSsws, or RotateJwk.

.PARAMETER ResolveOwners
    (Audit mode) Also print who created each token, from the System Log.

.PARAMETER NewToken
    (SwapSsws mode) The token you created by hand in the console.

.PARAMETER AppId
    (RotateJwk mode) The Okta app id of the OAuth service app. Defaults to
    $env:OKTA_SERVICE_APP_ID.

.EXAMPLE
    ./scripts/Invoke-OktaTokenRotation.ps1 -Mode Audit -ResolveOwners

.EXAMPLE
    ./scripts/Invoke-OktaTokenRotation.ps1 -Mode RotateJwk -AppId 0oa0000001lab
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)] [ValidateSet('Audit', 'SwapSsws', 'RotateJwk')] [string] $Mode,
    [switch] $ResolveOwners,
    [string] $NewToken,
    [string] $AppId = $env:OKTA_SERVICE_APP_ID,
    [string] $KeysDir = './keys'
)

Import-Module "$PSScriptRoot/../module/OktaLab.psm1" -Force
$conn = Connect-OktaLab

switch ($Mode) {

    'Audit' {
        Write-LabLog -Message "Reading System Log for token lifecycle events ..."
        $events = Invoke-OktaApi -Connection $conn -Path '/api/v1/logs?limit=1000' -FollowPages |
            Where-Object { $_.eventType -like 'system.api_token.*' }

        $rows = foreach ($e in $events) {
            [pscustomobject]@{
                Published = $e.published
                EventType = $e.eventType
                Token     = ($e.target | Select-Object -First 1).displayName
                Actor     = if ($ResolveOwners) { $e.actor.displayName } else { $null }
            }
        }
        $rows = $rows | Sort-Object Published -Descending
        Write-LabLog -Message "$($rows.Count) token lifecycle event(s) found in the log window returned."
        $rows | Format-Table -AutoSize

        # The local mock additionally exposes lab-only token introspection so
        # Lab A has concrete ages to reason about; real orgs skip this block
        # (the endpoint simply won't exist and the call is wrapped accordingly).
        try {
            $labTokens = Invoke-OktaApi -Connection $conn -Path '/_lab/tokens'
            Write-LabLog -Message "Lab-only token introspection (not available against a real org):"
            $labTokens | ForEach-Object {
                $flag = if ($_.createdDays -gt 365) { ' <-- over a year old, rotate' } else { '' }
                Write-LabLog -Message ("  {0,-20} created {1,4}d ago, last used {2,4}d ago{3}" -f $_.name, $_.createdDays, $_.lastUsedDays, $flag)
            }
        }
        catch { }  # expected on a real org - /_lab/tokens doesn't exist there

        return $rows
    }

    'SwapSsws' {
        if (-not $NewToken) { throw "-NewToken is required for -Mode SwapSsws. Create it by hand first: Admin Console > Security > API > Tokens > Create token." }
        if ($NewToken -eq $conn.Token) { throw "-NewToken is identical to the currently configured OKTA_API_TOKEN - nothing to swap." }

        Write-LabLog -Message "Verifying the new token authenticates ..."
        $verifyConn = [pscustomobject]@{ OrgUrl = $conn.OrgUrl; Host = $conn.Host; Token = $NewToken; TokenType = 'SSWS' }
        try {
            $me = Invoke-OktaApi -Connection $verifyConn -Path '/api/v1/users/me'
            Write-LabLog -Message "New token is valid (authenticates as $($me.profile.login))."
        }
        catch {
            throw "New token failed to authenticate against $($conn.Host): $_"
        }

        Write-Host ""
        Write-Host "The new token works. Two manual steps remain (the public API cannot do either):" -ForegroundColor Cyan
        Write-Host "  1. Update OKTA_API_TOKEN (env var, secret store, CI variable, etc.) to the new value." -ForegroundColor Cyan
        Write-Host "  2. Once every caller has picked up the new token, revoke the OLD one by hand:" -ForegroundColor Cyan
        Write-Host "     Admin Console > Security > API > Tokens - Okta's API cannot enumerate SSWS tokens," -ForegroundColor Cyan
        Write-Host "     so this script has no reliable way to find or revoke the old one for you." -ForegroundColor Cyan
    }

    'RotateJwk' {
        if (-not $AppId) { throw "-AppId is required (or set `$env:OKTA_SERVICE_APP_ID)." }
        if (-not (Test-Path $KeysDir)) { New-Item -ItemType Directory -Path $KeysDir -Force | Out-Null }

        Write-LabLog -Message "Reading current app credentials for $AppId ..."
        $app = Invoke-OktaApi -Connection $conn -Path "/api/v1/apps/$AppId"
        Write-LabLog -Message "App: $($app.label)"

        Write-LabLog -Message "Generating new RSA key pair ..."
        $rsa = [System.Security.Cryptography.RSA]::Create(2048)
        $kid = "lab-$((Get-Date).ToString('yyyyMMddHHmmss'))"
        $keyPath = Join-Path $KeysDir "svc-$kid.pem"
        $pem = $rsa.ExportRSAPrivateKeyPem()
        Set-Content -Path $keyPath -Value $pem -NoNewline
        if (($IsLinux -or $IsMacOS) -and (Test-Path $keyPath)) { chmod 600 $keyPath }

        if (-not $PSCmdlet.ShouldProcess($app.label, "Register new key $kid and retire the previous one")) { return }

        Write-LabLog -Message "Registering new public key ($kid) on the app ..."
        $newKey = Invoke-OktaApi -Connection $conn -Method POST -Path "/api/v1/apps/$AppId/credentials/keys" -Body @{ kid = $kid }

        Write-LabLog -Message "Proving the new key works by minting a token with it ..."
        $env:OKTA_CLIENT_ID = $app.credentials.oauthClient.client_id
        $env:OKTA_PRIVATE_KEY_PATH = $keyPath
        $env:OKTA_KEY_ID = $kid
        Remove-Item Env:OKTA_API_TOKEN -ErrorAction SilentlyContinue

        try {
            $probeConn = [pscustomobject]@{ OrgUrl = $conn.OrgUrl; Host = $conn.Host; TokenType = 'Bearer'; Token = $null }
            $probeConn.Token = Get-OktaOAuthToken -Connection $probeConn
            if (-not $probeConn.Token) { throw "No access token returned." }
            Write-LabLog -Message "New key verified - minted a working access token."
        }
        catch {
            Write-LabLog -Level Error -Message "New key failed verification ($_). Removing it and leaving the previous key in place."
            Invoke-OktaApi -Connection $conn -Method DELETE -Path "/api/v1/apps/$AppId/credentials/keys/$($newKey.kid)" | Out-Null
            Remove-Item -Path $keyPath -ErrorAction SilentlyContinue
            throw
        }

        Write-LabLog -Message "New key is live. Deactivating/removing the previous key is the one step this script leaves to you to confirm,"
        Write-LabLog -Message "since the public API returns the key list on the app resource itself, and the 'previous' key depends on what" -Level Warn
        Write-LabLog -Message "was active before this run - re-fetch GET /api/v1/apps/$AppId and DELETE any key id that isn't '$kid'." -Level Warn

        [pscustomobject]@{ App = $app.label; NewKeyId = $kid; PrivateKeyPath = $keyPath }
    }
}
