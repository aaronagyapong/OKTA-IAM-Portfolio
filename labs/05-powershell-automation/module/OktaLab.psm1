<#
.SYNOPSIS
    Shared auth, paging, and retry logic for the Okta + PowerShell lab scripts.

.DESCRIPTION
    Every script in scripts/ and lab/ dot-sources this module instead of
    rolling its own HTTP handling. It intentionally does three things that
    are easy to get wrong when you hand-roll Okta API calls:

      1. Only ever sends the API token / bearer token to the host you
         connected to (or to loopback, for the local mock). A copy-pasted
         base URL with a typo cannot leak your credential to a third party.
      2. Follows RFC 5988 Link headers for pagination instead of assuming
         a single page of results.
      3. Backs off on HTTP 429 using the X-Rate-Limit-Reset header (falling
         back to Retry-After, then a fixed delay), and retries 5xx errors
         with exponential backoff, instead of failing a whole run because
         of one transient blip.

    This module does not implement OAuth token refresh beyond minting a
    single access token per run (see Get-OktaOAuthToken) - these are lab /
    portfolio scripts, not a production SDK.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

function Connect-OktaLab {
    <#
    .SYNOPSIS
        Builds a connection object from environment variables and validates
        that it points somewhere sane before any script makes a call.

    .DESCRIPTION
        Reads, in priority order:
          - SSWS token auth:  $env:OKTA_ORG_URL, $env:OKTA_API_TOKEN
          - OAuth 2.0 (private_key_jwt) auth: $env:OKTA_ORG_URL,
            $env:OKTA_CLIENT_ID, $env:OKTA_PRIVATE_KEY_PATH, $env:OKTA_KEY_ID,
            $env:OKTA_SCOPES
        OAuth is used whenever $env:OKTA_API_TOKEN is not set, matching the
        pattern documented in the PowerShell doc ("Remove-Item Env:OKTA_API_TOKEN
        # OAuth is used when no SSWS token is set").
    #>
    [CmdletBinding()]
    param()

    if (-not $env:OKTA_ORG_URL) {
        throw "OKTA_ORG_URL is not set. Example: `$env:OKTA_ORG_URL = 'https://your-org.okta.com'"
    }

    $orgUri = [Uri]$env:OKTA_ORG_URL
    $isLoopback = $orgUri.Host -in @('127.0.0.1', 'localhost', '::1')

    if ($orgUri.Scheme -eq 'http' -and -not $isLoopback) {
        throw "Refusing to use plain HTTP against a non-loopback host ($($orgUri.Host)). Use https://, or point at 127.0.0.1 for the local mock."
    }

    $conn = [pscustomobject]@{
        OrgUrl    = $env:OKTA_ORG_URL.TrimEnd('/')
        Host      = $orgUri.Host
        AuthMode  = $null
        Token     = $null   # SSWS token, or OAuth access token once minted
        TokenType = $null   # 'SSWS' or 'Bearer'
    }

    if ($env:OKTA_API_TOKEN) {
        $conn.AuthMode  = 'SSWS'
        $conn.Token     = $env:OKTA_API_TOKEN
        $conn.TokenType = 'SSWS'
    }
    else {
        if (-not ($env:OKTA_CLIENT_ID -and $env:OKTA_PRIVATE_KEY_PATH -and $env:OKTA_KEY_ID)) {
            throw "No OKTA_API_TOKEN set, and OAuth env vars (OKTA_CLIENT_ID / OKTA_PRIVATE_KEY_PATH / OKTA_KEY_ID) are incomplete."
        }
        $conn.AuthMode  = 'OAuth'
        $conn.Token     = Get-OktaOAuthToken -Connection $conn
        $conn.TokenType = 'Bearer'
    }

    Write-LabLog -Level Info -Message "Connected to $($conn.Host) using $($conn.AuthMode) auth."
    return $conn
}

function Get-OktaOAuthToken {
    <#
    .SYNOPSIS
        Mints a short-lived OAuth 2.0 access token via the client_credentials
        grant with a private_key_jwt client assertion (RFC 7523 / Okta's
        documented service-app flow).
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)] [pscustomobject] $Connection
    )

    $keyPem = Get-Content -Raw -Path $env:OKTA_PRIVATE_KEY_PATH
    $rsa = [System.Security.Cryptography.RSA]::Create()
    $rsa.ImportFromPem($keyPem)

    $tokenEndpoint = "$($Connection.OrgUrl)/oauth2/v1/token"
    $now = [DateTimeOffset]::UtcNow
    $jwtHeader  = @{ alg = 'RS256'; typ = 'JWT'; kid = $env:OKTA_KEY_ID }
    $jwtPayload = @{
        iss = $env:OKTA_CLIENT_ID
        sub = $env:OKTA_CLIENT_ID
        aud = $tokenEndpoint
        iat = $now.ToUnixTimeSeconds()
        exp = $now.AddMinutes(5).ToUnixTimeSeconds()
        jti = [guid]::NewGuid().ToString()
    }

    $encode = {
        param($obj)
        $json = ($obj | ConvertTo-Json -Compress)
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
        [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    }
    $signingInput = "$(& $encode $jwtHeader).$(& $encode $jwtPayload)"
    $sigBytes = $rsa.SignData(
        [System.Text.Encoding]::UTF8.GetBytes($signingInput),
        [System.Security.Cryptography.HashAlgorithmName]::SHA256,
        [System.Security.Cryptography.RSASignaturePadding]::Pkcs1
    )
    $sig = [Convert]::ToBase64String($sigBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    $assertion = "$signingInput.$sig"

    $scopes = if ($env:OKTA_SCOPES) { $env:OKTA_SCOPES } else { 'okta.users.read okta.groups.read' }
    $body = @{
        grant_type            = 'client_credentials'
        scope                 = $scopes
        client_assertion_type = 'urn:ietf:params:oauth:client-assertion-type:jwt-bearer'
        client_assertion      = $assertion
    }

    $resp = Invoke-RestMethod -Method Post -Uri $tokenEndpoint -Body $body -ContentType 'application/x-www-form-urlencoded'
    return $resp.access_token
}

# ---------------------------------------------------------------------------
# Core HTTP wrapper: paging + retry + host allowlist
# ---------------------------------------------------------------------------

function Invoke-OktaApi {
    <#
    .SYNOPSIS
        Calls the Okta REST API with auth, Link-header pagination, and
        429 / 5xx retry handling.

    .PARAMETER Path
        API path beginning with /, e.g. '/api/v1/users'. Never pass a full
        URL here - that is exactly the mistake this function exists to
        prevent, since it re-derives the host from $Connection every call.

    .PARAMETER FollowPages
        When set, follows rel="next" Link headers and returns every page's
        items concatenated. Only valid for GET requests that return a JSON
        array.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)] [pscustomobject] $Connection,
        [Parameter(Mandatory)] [string] $Path,
        [ValidateSet('GET', 'POST', 'PUT', 'DELETE')] [string] $Method = 'GET',
        [object] $Body = $null,
        [switch] $FollowPages,
        [int] $MaxRetries = 5
    )

    if ($Path -notmatch '^/') {
        throw "Path must be relative and start with '/', got: $Path"
    }

    $uri = "$($Connection.OrgUrl)$Path"
    $uriHost = ([Uri]$uri).Host
    if ($uriHost -ne $Connection.Host) {
        throw "Refusing to send credentials to '$uriHost' - connection is scoped to '$($Connection.Host)'."
    }

    $results = [System.Collections.Generic.List[object]]::new()
    $nextUri = $uri
    $pageCount = 0

    do {
        $attempt = 0
        $response = $null

        while ($true) {
            $attempt++
            try {
                $headers = @{
                    Authorization = "$($Connection.TokenType) $($Connection.Token)"
                    Accept        = 'application/json'
                }
                $irmArgs = @{
                    Uri                     = $nextUri
                    Method                  = $Method
                    Headers                 = $headers
                    ResponseHeadersVariable = 'respHeaders'
                    StatusCodeVariable      = 'statusCode'
                    SkipHttpErrorCheck      = $true
                }
                if ($Body -ne $null) {
                    $irmArgs.Body = ($Body | ConvertTo-Json -Depth 10)
                    $irmArgs.ContentType = 'application/json'
                }

                $response = Invoke-RestMethod @irmArgs

                if ($statusCode -eq 429) {
                    $resetHeader = $respHeaders['X-Rate-Limit-Reset'] | Select-Object -First 1
                    $waitSeconds = 5
                    if ($resetHeader) {
                        $resetEpoch = [int]$resetHeader
                        $nowEpoch = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
                        $waitSeconds = [Math]::Max(1, $resetEpoch - $nowEpoch + 1)
                    }
                    elseif ($respHeaders['Retry-After']) {
                        $waitSeconds = [int]($respHeaders['Retry-After'] | Select-Object -First 1)
                    }
                    Write-LabLog -Level Warn -Message "429 from Okta. Waiting $waitSeconds s (attempt $attempt)."
                    Start-Sleep -Seconds $waitSeconds
                    if ($attempt -ge $MaxRetries) { throw "Exceeded $MaxRetries retries on 429 for $Path" }
                    continue
                }

                if ($statusCode -ge 500) {
                    $backoff = [Math]::Min(30, [Math]::Pow(2, $attempt))
                    Write-LabLog -Level Warn -Message "HTTP $statusCode from Okta. Backing off $backoff s (attempt $attempt)."
                    Start-Sleep -Seconds $backoff
                    if ($attempt -ge $MaxRetries) { throw "Exceeded $MaxRetries retries on 5xx for $Path" }
                    continue
                }

                if ($statusCode -ge 400) {
                    $detail = if ($response -and $response.errorSummary) { $response.errorSummary } else { "HTTP $statusCode" }
                    throw "Okta API error on $Method $Path`: $detail"
                }

                break
            }
            catch [System.Net.Http.HttpRequestException] {
                if ($attempt -ge $MaxRetries) { throw }
                $backoff = [Math]::Min(30, [Math]::Pow(2, $attempt))
                Write-LabLog -Level Warn -Message "Network error calling Okta ($_). Retrying in $backoff s."
                Start-Sleep -Seconds $backoff
            }
        }

        $pageCount++
        if ($response -is [System.Collections.IEnumerable] -and $response -isnot [string]) {
            foreach ($item in $response) { $results.Add($item) }
        }
        else {
            $results.Add($response)
        }

        $nextUri = $null
        if ($FollowPages -and $respHeaders.ContainsKey('Link')) {
            foreach ($link in ($respHeaders['Link'] -split ',')) {
                if ($link -match '<([^>]+)>;\s*rel="next"') {
                    $nextUri = $Matches[1]
                }
            }
        }
    } while ($nextUri)

    if ($FollowPages) {
        Write-LabLog -Level Info -Message "$Method $Path -> $($results.Count) item(s) across $pageCount page(s)."
        return $results
    }
    return $results[0]
}

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

function Write-LabLog {
    <#
    .SYNOPSIS
        Timestamped console logger. Never pass tokens or secrets to -Message;
        this function does not redact, it relies on callers not logging them.
    #>
    [CmdletBinding()]
    param(
        [ValidateSet('Info', 'Warn', 'Error')] [string] $Level = 'Info',
        [Parameter(Mandatory)] [string] $Message
    )
    $ts = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    $color = switch ($Level) { 'Warn' { 'Yellow' }; 'Error' { 'Red' }; default { 'Gray' } }
    Write-Host "[$ts] [$Level] $Message" -ForegroundColor $color
}

Export-ModuleMember -Function Connect-OktaLab, Get-OktaOAuthToken, Invoke-OktaApi, Write-LabLog
