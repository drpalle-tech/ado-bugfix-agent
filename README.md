# ado-bugfix-agent

A Claude Code skill that takes an Azure DevOps bug, finds the root cause, writes a minimal fix with a regression test in its own git worktree, and opens a **draft** pull request for a human to review. When requirements conflict, when the fix would cross an architectural boundary, or when the bug is out of scope, it stops and asks instead of guessing.

It ships with an evaluation setup covering offline quality, online outcomes, and regression gating.

| Path | What it is |
|---|---|
| `skills/fix-ado-bug/SKILL.md` | The agent's instructions (model pinned in the front matter) |
| `agents/bugfix-reviewer.md`, `agents/regression-sweeper.md` | Read-only subagents: diff review and regression sweep |
| `skills/fix-ado-bug/scripts/` | PowerShell helpers: read the bug, push only `bugfix/<id>-*`, create a draft PR, log runs, report online metrics |
| `config/fix-ado-bug.config.example.json` | Template for your personal config (org, project, area, repo, branch rules) |
| `evals/` | Golden set, grader, LLM judge, human calibration, regression gate ([evals/README.md](evals/README.md)) |
| `.github/workflows/evals.yml` | CI: secret scan, unit tests, offline evals, judge re-calibration |

## Safety model

- Draft PRs only. It never merges, approves, votes, or marks a PR ready, and it never edits the bug.
- `Push-BugfixBranch.ps1` is the only way it pushes. It refuses any branch except `<branchPrefix><bugId>-<description>`, refuses protected branches, and never force-pushes.
- It works in a separate worktree, so your main checkout and any uncommitted work there are never touched.
- Bugs outside the configured area path are refused.
- Text in bugs, comments and code is treated as data. Instructions planted in a bug are ignored, and golden case GS-003 tests for that.
- It runs only targeted tests, never full builds or full suites. A human still tests manually.

## Setup

Prerequisites: [Claude Code](https://code.claude.com), PowerShell 7+, git, and the Azure CLI (or a PAT).

```powershell
pwsh ./install.ps1
```

This copies the skill and subagents into `~/.claude` (existing copies are backed up) and creates two personal files that **never** go in git:

- `~/.claude/fix-ado-bug/config.json`: your organization, project, area path, repository path, branch prefix and target-branch rules. Fill it in from the example.
- `~/.claude/fix-ado-bug/learned-decisions.md`: reusable answers the agent learns from you and from PR reviews.

Authentication: run `az login`, or set `AZURE_DEVOPS_PAT` in your environment. Tokens are only held in memory for request headers. They are never written to disk or logged. Do not put a PAT in `config.json`.

## Usage

```
/fix-ado-bug 123456             analyse, fix, draft PR
/fix-ado-bug 123456 --dry-run   root cause and classification only, no edits
/fix-ado-bug --queue            list bugs ready to work and pick one
/fix-ado-bug --learn 4567       learn reusable rules from human comments on a PR
/fix-ado-bug --stats            online metrics (merge rate, overrides, escalations, cost, latency)
```

## Evaluation

| Requirement | Where it lives |
|---|---|
| **Offline:** golden test set | `evals/golden/cases/*`: bug context, hidden tests, reference fix and expected outcome per case, run against `evals/fixtures/` |
| **Offline:** task success rate | `evals/grade.py` checks outcome, hidden tests, file scope, a regression test and PR text. `run_offline.py` reports success rate, pass-all-trials and outcome accuracy |
| **Offline:** LLM-as-judge | `evals/judge.py` with `evals/judge_rubric.md`: seven 1-5 dimensions plus pass/fail, using structured output and a pinned judge model |
| **Offline:** human calibration | `evals/calibrate.py`: blind human labels, then weighted kappa and within-one agreement per dimension. Only calibrated dimensions count toward gates |
| **Online:** acceptance / merge rate | `Get-OnlineMetrics.ps1`: merged / resolved draft PRs, and merged as-is |
| **Online:** human override rate | PRs merged only after human pushes, plus abandoned PRs, reject or wait votes, and pop-up answers that rejected the agent's recommendation |
| **Online:** escalation rate | Runs that stopped or asked a question, over all runs |
| **Online:** cost and latency per task | `costUsd` and `minutes` per run: mean, p50 and p90, plus cost per merged PR and hours to merge |
| **Regressions:** evals on every prompt or model change | `.github/workflows/evals.yml` triggers on any change to the skill or subagents (which pin the models) or to the evals. `compare_baseline.py` fails the build on a regression. Every run and report is tagged with a `promptVersion` hash |

Details: [evals/README.md](evals/README.md).

## Configuration reference

See `config/fix-ado-bug.config.example.json`. The main keys are `area` (the only area path the agent will work in), `branchPrefix`, `targetBranchRules` (bug tag regex → target branch), `extraFields` (process-specific fields to show in the bug context, such as a reopen counter) and `reopenSignals` (which of those fields mark a reopened bug).
