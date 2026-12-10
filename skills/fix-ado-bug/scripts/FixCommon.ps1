# Shared helpers that need no network: config, personal data folder, prompt version, percentiles.
# Dot-source this file. Nothing here reads or prints credentials.

function Get-FixDataDir {
    $d = Join-Path (Join-Path $HOME '.claude') 'fix-ado-bug'
    New-Item -ItemType Directory -Force -Path $d | Out-Null
    return $d
}

# Personal config, never committed. FIX_ADO_BUG_CONFIG overrides the default location (used by the eval harness).
function Get-FixConfig {
    $path = if ($env:FIX_ADO_BUG_CONFIG) { $env:FIX_ADO_BUG_CONFIG } else { Join-Path (Get-FixDataDir) 'config.json' }
    if (-not (Test-Path $path)) {
        throw "Config not found at '$path'. Run install.ps1, then fill in config.json (see config/fix-ado-bug.config.example.json)."
    }
    $cfg = Get-Content -Raw -Path $path | ConvertFrom-Json
    foreach ($k in 'org', 'project', 'area', 'branchPrefix') {
        if (-not $cfg.$k) { throw "Config '$path' is missing '$k'." }
    }
    return $cfg
}

# Short hash of the prompt surface (skill + subagent definitions, which also pin the models).
# Must match evals/lib/prompt_version.py: files in this order, UTF-8, CRLF -> LF, concatenated, SHA-256, first 12 hex chars.
function Get-PromptVersion {
    param([string]$Root = (Join-Path $HOME '.claude'))
    $files = @(
        (Join-Path (Join-Path (Join-Path $Root 'skills') 'fix-ado-bug') 'SKILL.md'),
        (Join-Path (Join-Path $Root 'agents') 'bugfix-reviewer.md'),
        (Join-Path (Join-Path $Root 'agents') 'regression-sweeper.md')
    )
    $sb = [Text.StringBuilder]::new()
    foreach ($f in $files) {
        if (-not (Test-Path $f)) { return 'unknown' }
        [void]$sb.Append(((Get-Content -Raw -Path $f -Encoding UTF8) -replace "`r`n", "`n"))
    }
    $bytes = [Text.Encoding]::UTF8.GetBytes($sb.ToString())
    $hash = [Security.Cryptography.SHA256]::Create().ComputeHash($bytes)
    return (($hash | ForEach-Object { $_.ToString('x2') }) -join '').Substring(0, 12)
}

function Get-Percentile {
    param([double[]]$Values, [double]$P)
    $v = @($Values | Where-Object { $null -ne $_ } | Sort-Object)
    if (-not $v) { return $null }
    $rank = [Math]::Ceiling($P / 100 * $v.Count) - 1
    return $v[[Math]::Max(0, [Math]::Min($rank, $v.Count - 1))]
}
