# Creates a DRAFT pull request from an already pushed branch and links it to the bug. Never merges, never votes.
# Idempotent: if a PR already exists for the branch, it is returned instead of creating a second one.
param(
    [Parameter(Mandatory)][int]$BugId,
    [Parameter(Mandatory)][string]$Branch,
    [Parameter(Mandatory)][string]$Title,
    [Parameter(Mandatory)][string]$DescriptionFile,
    [string]$Target,
    [switch]$DryRun
)
. "$PSScriptRoot/AdoCommon.ps1"
$prefix = [regex]::Escape($script:FixConfig.branchPrefix)
if (-not $Target) { $Target = if ($script:FixConfig.defaultTarget) { $script:FixConfig.defaultTarget } else { 'main' } }

if ($Branch -notmatch "^$prefix\d+-[a-z0-9][a-z0-9-]*$") { throw "Branch '$Branch' does not match $($script:FixConfig.branchPrefix)<bugId>-<description>." }
if ($Branch -notmatch "^$prefix$BugId-") { throw "Branch '$Branch' does not carry bug id $BugId." }

$remote = (git remote get-url origin).Trim()
if ($remote -notmatch 'dev\.azure\.com/(?<org>[^/]+)/(?<proj>[^/]+)/_git/(?<repo>[^/]+?)/?$') { throw "Cannot read org/project/repo from the origin remote." }
$org = $Matches.org; $proj = [uri]::UnescapeDataString($Matches.proj); $repo = [uri]::UnescapeDataString($Matches.repo)
$api = "https://dev.azure.com/$org/$([uri]::EscapeDataString($proj))/_apis/git/repositories/$([uri]::EscapeDataString($repo))"

$ref = @((Invoke-Ado "$api/refs?filter=heads/$Branch&api-version=7.1").value)
if (-not $ref) { throw "Branch '$Branch' is not on the remote yet. Push it with Push-BugfixBranch.ps1." }

$existing = @((Invoke-Ado "$api/pullrequests?searchCriteria.sourceRefName=refs/heads/$Branch&searchCriteria.status=all&api-version=7.1").value)
if ($existing) {
    "PR already exists for this branch: $($existing[0].pullRequestId) ($($existing[0].status)). Not creating another."
    return
}

$desc = Get-Content -Raw -Path $DescriptionFile
if ($desc.Length -gt 3900) { Write-Warning "Description is $($desc.Length) chars; Azure DevOps allows 4000. Truncating."; $desc = $desc.Substring(0, 3900) + "`n...(truncated)" }

$body = @{
    sourceRefName = "refs/heads/$Branch"
    targetRefName = "refs/heads/$Target"
    title         = $Title
    description   = $desc
    isDraft       = $true
    workItemRefs  = @(@{ id = "$BugId" })
}
if ($DryRun) { "DRY RUN: would create draft PR '$Title' from $Branch to $Target in $proj/$repo, linked to bug $BugId."; return }

$pr = Invoke-Ado "$api/pullrequests?api-version=7.1" -Method POST -Body $body
$linked = @((Invoke-Ado "$api/pullRequests/$($pr.pullRequestId)/workitems?api-version=7.1").value).id
"Created draft PR $($pr.pullRequestId): https://dev.azure.com/$org/$([uri]::EscapeDataString($proj))/_git/$([uri]::EscapeDataString($repo))/pullrequest/$($pr.pullRequestId)"
"Linked work items: $($linked -join ', ')"
if ($linked -notcontains "$BugId") { Write-Warning "Bug $BugId is NOT linked to the PR. Link it manually." }
