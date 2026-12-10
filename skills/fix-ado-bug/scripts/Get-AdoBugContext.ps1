# Collects everything about one bug into <OutDir>/context.md (+ images in <OutDir>/attachments),
# or lists the bug queue. Read-only: changes nothing in Azure DevOps.
# Org, project, area, ready states and extra fields come from the personal config (see FixCommon.ps1).
# Exit codes: 0 ok, 2 bug is not in the configured area (refuse to work on it).
param(
    [int]$BugId,
    [string]$OutDir,
    [switch]$Queue,
    [switch]$AllAssignees,          # queue: include bugs assigned to other people
    [int]$MaxImages = 6
)
. "$PSScriptRoot/AdoCommon.ps1"
$cfg = $script:FixConfig
$Org = $cfg.org; $Project = $cfg.project; $Area = $cfg.area
$States = if ($cfg.queueStates) { @($cfg.queueStates) } else { @('Active') }
$base = "https://dev.azure.com/$Org/$([uri]::EscapeDataString($Project))"

if ($Queue) {
    $st = ($States | ForEach-Object { "'$_'" }) -join ','
    $who = if ($AllAssignees) { '' } else { " AND ([System.AssignedTo] = @Me OR [System.AssignedTo] = '')" }
    $q = @{ query = "SELECT [System.Id] FROM WorkItems WHERE [System.WorkItemType]='Bug' AND [System.AreaPath] UNDER '$Area' AND [System.State] IN ($st)$who ORDER BY [Microsoft.VSTS.Common.Priority], [System.ChangedDate] DESC" }
    $ids = @((Invoke-Ado "$base/_apis/wit/wiql?`$top=25&api-version=7.1" -Method POST -Body $q).workItems).id
    if (-not $ids) { 'No bugs in the queue.'; return }
    (Invoke-Ado "$base/_apis/wit/workitems?ids=$($ids -join ',')&fields=System.Id,System.Title,System.State,Microsoft.VSTS.Common.Priority,System.AssignedTo&api-version=7.1").value |
        ForEach-Object { "{0} | P{1} | {2} | {3} | {4}" -f $_.id, $_.fields.'Microsoft.VSTS.Common.Priority', $_.fields.'System.State', ($_.fields.'System.AssignedTo'.displayName ?? 'unassigned'), $_.fields.'System.Title' }
    return
}

if (-not $BugId -or -not $OutDir) { throw 'Give -BugId and -OutDir (or -Queue).' }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$wi = Invoke-Ado "$base/_apis/wit/workitems/$($BugId)?`$expand=relations&api-version=7.1"
$f = $wi.fields
if ($f.'System.WorkItemType' -ne 'Bug') { throw "Work item $BugId is a $($f.'System.WorkItemType'), not a Bug." }
$areaPath = $f.'System.AreaPath'
if ($areaPath -ne $Area -and -not $areaPath.StartsWith("$Area\")) {
    [Console]::Error.WriteLine("REFUSED: bug $BugId is in area '$areaPath', not under '$Area'.")
    exit 2
}

$me = (Invoke-Ado "https://dev.azure.com/$Org/_apis/connectionData").authenticatedUser.properties.Account.'$value'
$assignee = $f.'System.AssignedTo'
$assignedNote = if (-not $assignee) { 'unassigned' } elseif ($assignee.uniqueName -eq $me) { 'you' } else { "SOMEONE ELSE ($($assignee.displayName)): ask the user before working on it" }

$comments = @((Invoke-Ado "$base/_apis/wit/workItems/$BugId/comments?`$top=200&order=asc&api-version=7.1-preview.4").comments)

# Linked PRs with their status: only an ACTIVE one blocks a new run.
$prLines = foreach ($rel in @($wi.relations | Where-Object { $_.rel -eq 'ArtifactLink' -and $_.url -match 'PullRequestId/(.+)$' })) {
    $parts = [uri]::UnescapeDataString($Matches[1]) -split '/'
    try {
        $pr = Invoke-Ado "https://dev.azure.com/$Org/$($parts[0])/_apis/git/repositories/$($parts[1])/pullrequests/$($parts[2])?api-version=7.1"
        "  - PR $($pr.pullRequestId) | $($pr.status)$(if ($pr.isDraft) { ' (draft)' }) | $($pr.sourceRefName -replace '^refs/heads/','') -> $($pr.targetRefName -replace '^refs/heads/','') | $($pr.createdBy.displayName) | $($pr.title)"
    } catch { "  - PR $($parts[2]) | could not read status" }
}

# Images in repro steps and comments (UI bugs need them). Only Azure DevOps attachment URLs.
$html = ($f.'Microsoft.VSTS.TCM.ReproSteps', $f.'System.Description', ($comments.text -join "`n")) -join "`n"
$imgs = @([regex]::Matches($html, '<img[^>]*?src="([^"]+)"', 'IgnoreCase') | ForEach-Object { $_.Groups[1].Value } |
    Where-Object { $_ -match '^https://dev\.azure\.com/.+/_apis/wit/attachments/' } | Select-Object -Unique -First $MaxImages)
$saved = @()
if ($imgs) {
    $ad = Join-Path $OutDir 'attachments'; New-Item -ItemType Directory -Force -Path $ad | Out-Null
    $n = 0
    foreach ($u in $imgs) {
        $n++; $name = [regex]::Match($u, 'fileName=([^&]+)').Groups[1].Value
        if (-not $name) { $name = "image$n.png" }
        $p = Join-Path $ad ("{0:D2}-{1}" -f $n, ([uri]::UnescapeDataString($name) -replace '[\\/:*?"<>|]', '_'))
        try { Invoke-Ado $u -OutFile $p; $saved += $p } catch { }
    }
}

# Process-specific fields (target version, reopen counters, ...) are listed in the config as label -> field reference.
$extra = @()
if ($cfg.extraFields) {
    foreach ($p in $cfg.extraFields.PSObject.Properties) { $extra += "$($p.Name): $($f.($p.Value))" }
}

$out = [Collections.Generic.List[string]]::new()
function Add($s) { $out.Add($s) }
Add "# Bug ${BugId}: $($f.'System.Title')"
Add "- State: $($f.'System.State') | Area: $areaPath | Priority: $($f.'Microsoft.VSTS.Common.Priority') | Severity: $($f.'Microsoft.VSTS.Common.Severity')"
Add "- Assigned to: $assignedNote"
if ($extra) { Add "- $($extra -join ' | ')" }
Add "- Tags: $($f.'System.Tags')"
Add "- URL: $base/_workitems/edit/$BugId"
Add "- Linked PRs: $(if ($prLines) { '' } else { 'none' })"
foreach ($l in $prLines) { Add $l }
Add "- Images saved: $(if ($saved) { $saved.Count } else { 'none' })"
foreach ($s in $saved) { Add "  - $s" }
Add ''
Add '## Repro steps'
Add (ConvertFrom-AdoHtml $f.'Microsoft.VSTS.TCM.ReproSteps')
Add ''
Add '## Description'
Add (ConvertFrom-AdoHtml $f.'System.Description')
Add ''
Add '## Acceptance criteria'
Add (ConvertFrom-AdoHtml $f.'Microsoft.VSTS.Common.AcceptanceCriteria')
Add ''
Add "## Discussion ($($comments.Count) comments, oldest first; QA observations are often the newest)"
foreach ($c in $comments) {
    $t = ConvertFrom-AdoHtml $c.text
    if ($t.Length -gt 2000) { $t = $t.Substring(0, 2000) + ' [truncated]' }
    Add "### $($c.createdBy.displayName), $($c.createdDate)"
    Add $t
}
$out -join "`n" | Set-Content -Path (Join-Path $OutDir 'context.md') -Encoding UTF8
"Wrote $(Join-Path $OutDir 'context.md')"
