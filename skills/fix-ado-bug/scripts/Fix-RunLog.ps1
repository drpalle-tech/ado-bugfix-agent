# Run log for online metrics: one JSON line per real run in ~/.claude/fix-ado-bug/runs.jsonl
# (personal, outside the skill folder, never committed). Offline eval runs are not logged here.
#   Add a run:  -BugId 123 -Outcome pr-created -Confidence High -ToolCalls 31 -Minutes 18 -Models 'opus,sonnet,haiku'
#               -Questions 1 -RecommendationsRejected 0 [-PrId 4567] [-Tokens 812000] [-CostUsd 3.10] [-Note '...']
#   Summary:    -Stats [-Days 30]      (local only; Get-OnlineMetrics.ps1 adds merge/override data from Azure DevOps)
param(
    [int]$BugId,
    [ValidateSet('pr-created', 'dry-run', 'stopped-question', 'stopped-architecture', 'stopped-no-repro', 'refused', 'failed')]
    [string]$Outcome,
    [ValidateSet('High', 'Medium', 'Low', 'n/a')][string]$Confidence = 'n/a',
    [int]$ToolCalls,
    [double]$Minutes,
    [string]$Models,
    [int]$Questions = 0,
    [int]$RecommendationsRejected = 0,
    [int]$PrId,
    [long]$Tokens,
    [double]$CostUsd = -1,
    [string]$Note,
    [switch]$Stats,
    [int]$Days = 30
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/FixCommon.ps1"
$log = Join-Path (Get-FixDataDir) 'runs.jsonl'

function Read-Runs([int]$Days) {
    if (-not (Test-Path $log)) { return @() }
    $since = (Get-Date).AddDays(-$Days)
    @(Get-Content $log | Where-Object { $_ } | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { [datetime]$_.date -ge $since })
}

if ($Stats) {
    $runs = Read-Runs $Days
    if (-not $runs) { "No runs in the last $Days days."; return }
    $escalated = @($runs | Where-Object { $_.outcome -like 'stopped-*' -or $_.questions -gt 0 })
    $asked = ($runs | Measure-Object questions -Sum).Sum
    $rejected = ($runs | Measure-Object recommendationsRejected -Sum).Sum
    $cost = @($runs | Where-Object { $_.costUsd -ge 0 } | ForEach-Object { [double]$_.costUsd })
    $mins = @($runs | ForEach-Object { [double]$_.minutes })
    "Runs in the last $Days days: $($runs.Count)"
    $runs | Group-Object outcome | Sort-Object Count -Descending | ForEach-Object { "  {0,-22} {1}" -f $_.Name, $_.Count }
    $prs = @($runs | Where-Object outcome -eq 'pr-created')
    if ($prs) { "PR confidence: " + (($prs | Group-Object confidence | ForEach-Object { "$($_.Name) $($_.Count)" }) -join ', ') }
    "Escalation rate: {0:P0} ({1} of {2} runs needed a human decision)" -f ($escalated.Count / $runs.Count), $escalated.Count, $runs.Count
    if ($asked) { "Recommendation override rate: {0:P0} ({1} of {2} answers differed from the agent's recommendation)" -f ($rejected / $asked), $rejected, $asked }
    "Latency per task (minutes): p50 {0:N1} | p90 {1:N1}" -f (Get-Percentile $mins 50), (Get-Percentile $mins 90)
    if ($cost) { "Cost per task (USD, {0} runs with cost): mean {1:N2} | p50 {2:N2} | p90 {3:N2}" -f $cost.Count, ($cost | Measure-Object -Average).Average, (Get-Percentile $cost 50), (Get-Percentile $cost 90) }
    "Avg tool calls: {0:N0}" -f ($runs | Measure-Object toolCalls -Average).Average
    return
}

if (-not $BugId -or -not $Outcome) { throw 'Give -BugId and -Outcome (or -Stats).' }
$entry = [ordered]@{
    date = (Get-Date).ToString('s'); bug = $BugId; outcome = $Outcome; confidence = $Confidence
    toolCalls = $ToolCalls; minutes = $Minutes; models = $Models; promptVersion = (Get-PromptVersion)
    questions = $Questions; recommendationsRejected = $RecommendationsRejected
    pr = $PrId; tokens = $Tokens; costUsd = $CostUsd; note = $Note
}
($entry | ConvertTo-Json -Compress) | Add-Content -Path $log -Encoding UTF8
"Logged run for bug $BugId ($Outcome)."
