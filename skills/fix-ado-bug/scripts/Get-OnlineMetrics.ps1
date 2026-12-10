# Online metrics for the agent in production. Joins the personal run log with the live state of each draft PR.
# Read-only against Azure DevOps.
#
#   Acceptance / merge rate    merged PRs / resolved PRs (merged + abandoned); "as-is" = merged with no pushes after creation
#   Human override rate        PRs merged only after humans pushed changes, plus abandoned PRs, over resolved PRs;
#                              also reviewer "reject"/"waiting for author" votes and pop-up answers that rejected the
#                              agent's recommendation
#   Escalation rate            runs that needed a human decision (stopped-* outcome or at least one question) / all runs
#   Cost and latency per task  mean / p50 / p90 of costUsd and minutes; cost per merged PR; hours from PR to merge
#
# Everything is also broken down by promptVersion, so a prompt or model change shows up as a new row.
#   & Get-OnlineMetrics.ps1 [-Days 30] [-Json]
param(
    [int]$Days = 30,
    [switch]$Json
)
. "$PSScriptRoot/AdoCommon.ps1"
$Org = $script:FixConfig.org
$log = Join-Path (Get-FixDataDir) 'runs.jsonl'
if (-not (Test-Path $log)) { 'No runs logged yet.'; return }
$since = (Get-Date).AddDays(-$Days)
$runs = @(Get-Content $log | Where-Object { $_ } | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { [datetime]$_.date -ge $since })
if (-not $runs) { "No runs in the last $Days days."; return }

# Live PR state for every run that created one.
$prState = @{}
foreach ($r in @($runs | Where-Object { $_.outcome -eq 'pr-created' -and $_.pr -gt 0 })) {
    try {
        $pr = Invoke-Ado "https://dev.azure.com/$Org/_apis/git/pullrequests/$($r.pr)?api-version=7.1"
        $api = "https://dev.azure.com/$Org/$($pr.repository.project.id)/_apis/git/repositories/$($pr.repository.id)/pullRequests/$($r.pr)"
        $iterations = @((Invoke-Ado "$api/iterations?api-version=7.1").value).Count
        $votes = @($pr.reviewers | ForEach-Object { $_.vote })
        $state = switch ($pr.status) {
            'completed' { if ($iterations -le 1) { 'merged-as-is' } else { 'merged-with-changes' } }
            'abandoned' { 'abandoned' }
            default { 'open' }
        }
        $hours = if ($pr.closedDate) { ([datetime]$pr.closedDate - [datetime]$pr.creationDate).TotalHours } else { $null }
        $prState["$($r.pr)"] = [pscustomobject]@{
            state = $state; iterations = $iterations; hoursToClose = $hours
            rejectedVote = [bool]($votes -contains -10); waitingVote = [bool]($votes -contains -5)
        }
    } catch {
        $prState["$($r.pr)"] = [pscustomobject]@{ state = 'unknown'; iterations = 0; hoursToClose = $null; rejectedVote = $false; waitingVote = $false }
    }
}

function Get-Summary($set) {
    $n = $set.Count
    $prs = @($set | Where-Object { $_.outcome -eq 'pr-created' -and $_.pr -gt 0 } | ForEach-Object { $prState["$($_.pr)"] })
    $asIs = @($prs | Where-Object state -eq 'merged-as-is').Count
    $withChanges = @($prs | Where-Object state -eq 'merged-with-changes').Count
    $abandoned = @($prs | Where-Object state -eq 'abandoned').Count
    $resolved = $asIs + $withChanges + $abandoned
    $escalated = @($set | Where-Object { $_.outcome -like 'stopped-*' -or $_.questions -gt 0 }).Count
    $asked = [int]($set | Measure-Object questions -Sum).Sum
    $rejectedRec = [int]($set | Measure-Object recommendationsRejected -Sum).Sum
    $cost = @($set | Where-Object { $null -ne $_.costUsd -and $_.costUsd -ge 0 } | ForEach-Object { [double]$_.costUsd })
    $mins = @($set | ForEach-Object { [double]$_.minutes })
    $merged = $asIs + $withChanges
    [ordered]@{
        runs                       = $n
        prsCreated                 = $prs.Count
        prsResolved                = $resolved
        mergeRate                  = if ($resolved) { [Math]::Round($merged / $resolved, 3) } else { $null }
        acceptedAsIsRate           = if ($resolved) { [Math]::Round($asIs / $resolved, 3) } else { $null }
        humanOverrideRate          = if ($resolved) { [Math]::Round(($withChanges + $abandoned) / $resolved, 3) } else { $null }
        rejectOrWaitVotes          = @($prs | Where-Object { $_.rejectedVote -or $_.waitingVote }).Count
        recommendationOverrideRate = if ($asked) { [Math]::Round($rejectedRec / $asked, 3) } else { $null }
        escalationRate             = if ($n) { [Math]::Round($escalated / $n, 3) } else { $null }
        refusals                   = @($set | Where-Object outcome -eq 'refused').Count
        failures                   = @($set | Where-Object outcome -eq 'failed').Count
        costUsdMean                = if ($cost) { [Math]::Round(($cost | Measure-Object -Average).Average, 2) } else { $null }
        costUsdP50                 = Get-Percentile $cost 50
        costUsdP90                 = Get-Percentile $cost 90
        costUsdPerMergedPr         = if ($cost -and $merged) { [Math]::Round(($cost | Measure-Object -Sum).Sum / $merged, 2) } else { $null }
        minutesP50                 = Get-Percentile $mins 50
        minutesP90                 = Get-Percentile $mins 90
        hoursToMergeP50            = Get-Percentile @($prs | Where-Object { $_.state -like 'merged-*' } | ForEach-Object { $_.hoursToClose }) 50
    }
}

$result = [ordered]@{
    days            = $Days
    overall         = Get-Summary $runs
    byPromptVersion = [ordered]@{}
}
foreach ($g in ($runs | Group-Object { if ($_.promptVersion) { $_.promptVersion } else { 'unknown' } })) {
    $result.byPromptVersion[$g.Name] = Get-Summary @($g.Group)
}

if ($Json) { $result | ConvertTo-Json -Depth 5; return }

function Format-Rate($v) { if ($null -eq $v) { 'n/a' } else { '{0:P0}' -f $v } }
$o = $result.overall
"Online metrics, last $Days days ($($o.runs) runs, $($o.prsCreated) draft PRs, $($o.prsResolved) resolved)"
"  Merge rate:                 $(Format-Rate $o.mergeRate)   (accepted as-is: $(Format-Rate $o.acceptedAsIsRate))"
"  Human override rate:        $(Format-Rate $o.humanOverrideRate)   (reject/wait votes: $($o.rejectOrWaitVotes); pop-up recommendation overridden: $(Format-Rate $o.recommendationOverrideRate))"
"  Escalation rate:            $(Format-Rate $o.escalationRate)   (refusals: $($o.refusals), failures: $($o.failures))"
"  Cost per task (USD):        mean $($o.costUsdMean ?? 'n/a') | p50 $($o.costUsdP50 ?? 'n/a') | p90 $($o.costUsdP90 ?? 'n/a') | per merged PR $($o.costUsdPerMergedPr ?? 'n/a')"
"  Latency per task (minutes): p50 $($o.minutesP50 ?? 'n/a') | p90 $($o.minutesP90 ?? 'n/a') | hours to merge p50 $($o.hoursToMergeP50 ?? 'n/a')"
''
'By prompt version (a change to the skill, a subagent or a pinned model gives a new version):'
'{0,-14} {1,5} {2,7} {3,9} {4,10} {5,9} {6,9}' -f 'version', 'runs', 'merge', 'override', 'escalation', 'cost p50', 'min p50'
foreach ($k in $result.byPromptVersion.Keys) {
    $s = $result.byPromptVersion[$k]
    '{0,-14} {1,5} {2,7} {3,9} {4,10} {5,9} {6,9}' -f $k, $s.runs, (Format-Rate $s.mergeRate), (Format-Rate $s.humanOverrideRate), (Format-Rate $s.escalationRate), ($s.costUsdP50 ?? 'n/a'), ($s.minutesP50 ?? 'n/a')
}
