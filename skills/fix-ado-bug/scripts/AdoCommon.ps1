# Shared Azure DevOps helpers for the fix-ado-bug scripts. Dot-source this file.
# Auth: AZURE_DEVOPS_PAT env var if set, otherwise an Azure CLI token (`az login`).
# Tokens are only held in memory for the request headers; they are never printed or written to disk.

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/FixCommon.ps1"

# Never fail silently: print the error where the caller will see it, and exit non-zero.
trap {
    [Console]::Error.WriteLine("ERROR in $(Split-Path -Leaf $MyInvocation.ScriptName) line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)")
    exit 1
}

$script:FixConfig = Get-FixConfig

function Get-AdoHeaders {
    if ($env:AZURE_DEVOPS_PAT) {
        $b = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes(":$($env:AZURE_DEVOPS_PAT)"))
        return @{ Authorization = "Basic $b" }
    }
    # 499b84ac-1321-427f-aa17-267ca6975798 is the public, well-known Azure DevOps resource id (same for every tenant).
    $t = az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 --query accessToken -o tsv 2>$null
    if (-not $t) { throw "Not authenticated to Azure DevOps. Run 'az login' or set AZURE_DEVOPS_PAT." }
    return @{ Authorization = "Bearer $t" }
}

$script:AdoHeaders = Get-AdoHeaders

# GET/POST/PUT with retry on 429/5xx (Azure DevOps returns transient 503 pages fairly often).
function Invoke-Ado {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [string]$Method = 'GET',
        $Body,
        [string]$OutFile,
        [switch]$Raw
    )
    for ($i = 1; $i -le 4; $i++) {
        try {
            $p = @{ Uri = $Uri; Method = $Method; Headers = $script:AdoHeaders; ErrorAction = 'Stop' }
            if ($null -ne $Body) {
                $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 30 }
                $p.Body = [Text.Encoding]::UTF8.GetBytes($json)
                $p.ContentType = 'application/json; charset=utf-8'
            }
            if ($OutFile) { Invoke-WebRequest @p -OutFile $OutFile | Out-Null; return }
            if ($Raw) { return (Invoke-WebRequest @p).Content }
            return Invoke-RestMethod @p
        } catch {
            $code = $_.Exception.Response.StatusCode.value__
            if ($i -lt 4 -and (-not $code -or $code -ge 500 -or $code -eq 429)) { Start-Sleep -Seconds (2 * $i); continue }
            throw
        }
    }
}

# Work item / comment HTML -> readable text. Keeps image and link URLs, turns <code> into backticks.
function ConvertFrom-AdoHtml {
    param([string]$Html)
    if (-not $Html) { return '' }
    $s = $Html
    $s = [regex]::Replace($s, '<img[^>]*?src="([^"]+)"[^>]*>', { param($m) "[image: $($m.Groups[1].Value)]" }, 'IgnoreCase')
    $s = [regex]::Replace($s, '<a[^>]*?href="([^"#][^"]*)"[^>]*>(.*?)</a>', { param($m) "$($m.Groups[2].Value) ($($m.Groups[1].Value))" }, 'IgnoreCase, Singleline')
    $s = [regex]::Replace($s, '</?code[^>]*>', '`', 'IgnoreCase')
    $s = [regex]::Replace($s, '<li[^>]*>', "`n- ", 'IgnoreCase')
    $s = [regex]::Replace($s, '<(br|/p|/div|/tr|/h\d|/ol|/ul|/table)[^>]*>', "`n", 'IgnoreCase')
    $s = [regex]::Replace($s, '</t[dh]>', ' | ', 'IgnoreCase')
    $s = [regex]::Replace($s, '<[^>]+>', '')
    $s = [System.Net.WebUtility]::HtmlDecode($s)
    $s = [regex]::Replace($s, '[ \t ]+', ' ')
    $s = (($s -split "`n") | ForEach-Object { $_.Trim() }) -join "`n"
    $s = [regex]::Replace($s, '\n{3,}', "`n`n")
    $s = [regex]::Replace($s, '\n\n(?=- )', "`n")
    return $s.Trim()
}

function Get-SafeName([string]$Path) { ($Path.TrimStart('/') -replace '[\\/:*?"<>|]', '_') }
