# Installs the skill and its two subagents into ~/.claude, and creates the personal files
# (config.json, learned-decisions.md) that stay out of git. Existing installed copies are backed up.
#   pwsh ./install.ps1            install for real use
#   pwsh ./install.ps1 -Eval      also used by CI: installs without creating a personal config
param([switch]$Eval)
$ErrorActionPreference = 'Stop'
$claude = Join-Path $HOME '.claude'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

function Copy-WithBackup($src, $dst) {
    if (Test-Path $dst) { Move-Item $dst "$dst.bak-$stamp" }
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Copy-Item -Recurse $src $dst
}

Copy-WithBackup (Join-Path $PSScriptRoot 'skills/fix-ado-bug') (Join-Path $claude 'skills/fix-ado-bug')
foreach ($a in 'bugfix-reviewer.md', 'regression-sweeper.md') {
    Copy-WithBackup (Join-Path $PSScriptRoot "agents/$a") (Join-Path $claude "agents/$a")
}

$data = Join-Path $claude 'fix-ado-bug'
New-Item -ItemType Directory -Force -Path $data | Out-Null
$ld = Join-Path $data 'learned-decisions.md'
if (-not (Test-Path $ld)) {
    "# Learned decisions`n`nReusable answers from the user and from human PR reviews. Personal: never commit this file.`n" | Set-Content $ld -Encoding UTF8
}
if (-not $Eval) {
    $cfg = Join-Path $data 'config.json'
    if (-not (Test-Path $cfg)) {
        Copy-Item (Join-Path $PSScriptRoot 'config/fix-ado-bug.config.example.json') $cfg
        "Created $cfg - fill in your organization, project, area and repository before the first run."
    }
}
"Installed fix-ado-bug into $claude"
