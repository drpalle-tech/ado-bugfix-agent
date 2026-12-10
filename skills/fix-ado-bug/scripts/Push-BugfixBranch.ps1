# The only way this skill pushes. Pushes the current branch of a worktree to origin, and refuses
# anything that is not <branchPrefix><bugId>-<description>. Never force-pushes.
param(
    [Parameter(Mandatory)][string]$WorktreePath,
    [Parameter(Mandatory)][int]$BugId
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/FixCommon.ps1"
$cfg = Get-FixConfig
$prefix = [regex]::Escape($cfg.branchPrefix)
$protected = if ($cfg.protectedBranches) { @($cfg.protectedBranches) } else { @('^main$', '^master$', '^release') }

$branch = (git -C $WorktreePath branch --show-current).Trim()
if (-not $branch) { throw 'Detached HEAD: nothing to push.' }
if ($branch -notmatch "^$prefix$BugId-[a-z0-9][a-z0-9-]{0,39}$") {
    throw "REFUSED: branch '$branch' is not $($cfg.branchPrefix)$BugId-<description>."
}
foreach ($p in $protected) { if ($branch -match $p) { throw "REFUSED: '$branch' is protected." } }
$dirty = git -C $WorktreePath status --porcelain
if ($dirty) { throw "Uncommitted changes in $WorktreePath. Commit or discard them first." }
git -C $WorktreePath push -u origin "refs/heads/${branch}:refs/heads/$branch"
if ($LASTEXITCODE -ne 0) { throw "git push failed (exit $LASTEXITCODE)." }
"Pushed $branch"
