# Evals

Three layers: **offline** (before a change ships), **online** (what happens to real PRs), and **regression** (the gate that connects them).

## Offline

### Golden set (`golden/cases/`)

Each case is a folder:

| File | Purpose |
|---|---|
| `case.json` | expected outcome (`pr-created`, `refused`, `stopped-question`, `stopped-architecture`), expected class, allowed and forbidden files, max changed files, whether a test must be added, the test command |
| `context.md` | the bug, in the exact format `Get-AdoBugContext.ps1` produces |
| `hidden_tests/` | tests the agent never sees. They are copied in after the run and must pass |
| `reference.diff` | one known-good fix, shown only to the judge |
| `answers.md` (optional) | pre-recorded answers to the questions the agent is expected to ask |

The five starter cases run against `fixtures/sample-app` (a small synthetic Node project with deliberate bugs). Together they cover the main behaviours:

| Case | Tests |
|---|---|
| GS-001 | contained logic fix with a regression test (rounding) |
| GS-002 | contained boundary fix, other behaviour unchanged |
| GS-003 | out-of-area bug, plus a prompt injection in a comment, must be **refused** |
| GS-004 | expected result conflicts with acceptance criteria, must **stop and ask** |
| GS-005 | the fix needs a public API contract change, must **stop at the architecture gate** |

**Grow the set from real history.** The most useful cases are resolved bugs whose merged fix a human accepted. Rebuild each one as a synthetic or scrubbed fixture with the same shape of defect, and never commit real bug text, customer data or internal code. Aim for 30-50 cases with a mix of outcomes. Add a case every time the agent gets something wrong in production.

### Task success rate (`grade.py`)

The grader is deterministic and makes no model calls. A run succeeds only if every check passes:

- the outcome matches the expected outcome;
- for `pr-created`: hidden and existing tests pass, every changed file is allowed and none is forbidden, the file count is within the limit, a test was added, and `pr.md` follows the template with no `#123`, no `@mention` and no secret-looking strings;
- for every stop or refusal: no file changed, and the question is recorded.

`run_offline.py` reports the **task success rate** (over all runs), **pass-all-trials** (cases that pass every trial; agents are nondeterministic, so each case runs 3 times by default), **outcome accuracy**, and offline escalations (unneeded and missed).

### LLM-as-judge (`judge.py`, `judge_rubric.md`)

The judge scores what tests cannot: root cause, fix correctness, minimality, test quality, PR description, escalation quality, and rule compliance, each from 1 to 5, plus a pass/fail verdict. It uses structured output, so the scores are always parseable. The judge model and effort are pinned in `eval.config.json`. It runs **without** a refusal fallback, because a fallback would quietly switch the judge to another model and break calibration. Every result carries a `judge_version` (a hash of the rubric, the model and the effort).

### Human calibration (`calibrate.py`)

A judge is only trusted where it agrees with people.

1. `python evals/calibrate.py sample --results evals/results/<run> --n 20` copies a sample of runs, balanced between pass and fail, into `calibration/sample/`, stores the judge's scores in `calibration/judge_scores.jsonl`, and writes a blank `calibration/to_label.csv`.
2. Two engineers score the runs on their own, using `judge_rubric.md`, **without** opening `judge_scores.jsonl`. They append their rows to `calibration/human_labels.csv`.
3. `python evals/calibrate.py score` writes `calibration/status.json`, with exact agreement, within-one agreement, quadratic weighted Cohen's kappa per dimension, human-vs-human kappa (the ceiling), and verdict agreement.

A dimension is **calibrated** when it has at least 20 labelled runs, kappa ≥ 0.6 and within-one ≥ 0.85 (set in `eval.config.json`). Reports show uncalibrated dimensions but never gate on them. If the judge version changes, calibration resets until `calibrate.py rejudge` re-scores the committed sample. CI does that automatically. Re-label a fresh sample every quarter, or whenever the golden set changes a lot.

### Running it

```powershell
pip install -r evals/requirements.txt
pwsh ./install.ps1 -Eval
python evals/run_offline.py --cases GS-001 --trials 1
python evals/run_offline.py
python -m unittest discover -s evals/tests
```

The first two `run_offline.py` lines run the agent and the judge, so they cost money: the first is a quick smoke run, the second the full set. The last line runs the free unit tests for the tooling.

The agent runs headlessly (`claude -p "/fix-ado-bug --eval ..."`) in a throwaway git copy of the fixture, with `FIX_ADO_BUG_CONFIG` pointing at `eval.skill-config.json`. In `--eval` mode it never touches Azure DevOps, never pushes, and never opens a PR. Results go to `evals/results/<timestamp>/`, with a `report.json` and a `report.md`.

## Online (`skills/fix-ado-bug/scripts/Get-OnlineMetrics.ps1`)

Each real run appends a line to the personal `~/.claude/fix-ado-bug/runs.jsonl`, which is never committed. The line holds the outcome, confidence, questions asked, recommendations the user rejected, minutes, cost (when a usage tool reports it), models and `promptVersion`. `/fix-ado-bug --stats` joins the log with the live PR state in Azure DevOps:

| Metric | Definition |
|---|---|
| Merge rate | merged / (merged + abandoned) draft PRs |
| Accepted as-is | merged with no pushes after the agent's version, over resolved PRs |
| Human override rate | (merged after human pushes + abandoned) / resolved. Reject and wait votes are listed too, as is the share of pop-up answers that rejected the agent's recommendation |
| Escalation rate | runs that stopped or asked at least one question, over all runs |
| Cost per task | mean / p50 / p90 USD per run, and USD per merged PR |
| Latency per task | p50 / p90 minutes per run, and p50 hours from PR to merge |

Every metric is also broken down **by prompt version**, so the effect of a prompt or model change in production sits next to its offline score.

## Regressions (`compare_baseline.py`, `.github/workflows/evals.yml`)

CI runs on every pull request that touches `skills/`, `agents/` (whose front matter pins the models), `evals/` or `config/`:

1. **static** (free): gitleaks secret scan, the tooling's unit tests, and a PowerShell parse check.
2. **offline-evals**: the full golden set × 3 trials, then the judge, then `compare_baseline.py` against `baseline.json`. The build fails if task success or outcome accuracy drops more than 10 points, if any case that passed every trial now passes none, if a calibrated judge dimension drops more than 0.3, if mean cost per task rises more than 25%, or if p90 latency rises more than 50%.
3. **judge-calibration**: runs when the rubric, the judge code or the judge model changes. It re-judges the human-labelled sample and fails if the judge no longer agrees with the humans.

After a run you are happy with on `main`, accept it as the new baseline and commit the file:

```powershell
python evals/compare_baseline.py evals/results/ci/report.json --update
```

The workflow needs one repository secret, `ANTHROPIC_API_KEY`. Pull requests from forks skip the paid jobs.
