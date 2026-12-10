# Lists the human review comments on a PR (for /fix-ado-bug --learn). Read-only.
# Skips system threads and comments written by an automated reviewer (signature text from the config).
param(
    [Parameter(Mandatory)][int]$PrId
)
. "$PSScriptRoot/AdoCommon.ps1"
$Org = $script:FixConfig.org
$BotSignature = if ($script:FixConfig.botSignature) { $script:FixConfig.botSignature } else { 'Automated review by' }
$pr = Invoke-Ado "https://dev.azure.com/$Org/_apis/git/pullrequests/$($PrId)?api-version=7.1"
$api = "https://dev.azure.com/$Org/$($pr.repository.project.id)/_apis/git/repositories/$($pr.repository.id)/pullRequests/$PrId"
"# PR $PrId | $($pr.status) | $($pr.title)"
foreach ($t in @((Invoke-Ado "$api/threads?api-version=7.1").value)) {
    if ($t.isDeleted -or $t.properties.CodeReviewThreadType) { continue }
    $human = @($t.comments | Where-Object { $_.commentType -eq 'text' -and -not $_.isDeleted -and $_.content -and $_.content -notmatch [regex]::Escape($BotSignature) })
    if (-not $human) { continue }
    $loc = if ($t.threadContext) { "$($t.threadContext.filePath):$($t.threadContext.rightFileStart.line)" } else { 'general' }
    "## Thread $($t.id) | $($t.status) | $loc"
    foreach ($c in $human) {
        $txt = $c.content; if ($txt.Length -gt 600) { $txt = $txt.Substring(0, 600) + ' [truncated]' }
        "- $($c.author.displayName): $txt"
    }
}
