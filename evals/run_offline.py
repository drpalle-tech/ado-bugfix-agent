"""Offline eval: runs the installed fix-ado-bug skill headlessly on every golden case, grades it, judges it, reports.

  python evals/run_offline.py                      # all cases, trials from eval.config.json
  python evals/run_offline.py --cases GS-001 --trials 1
  python evals/run_offline.py --no-judge           # deterministic grading only (no extra API spend)
  python evals/run_offline.py --rejudge evals/results/<run>   # re-judge an existing results folder

Needs: the skill installed (pwsh ./install.ps1 -Eval), the `claude` CLI, node, git, and credentials for the
Anthropic API (ANTHROPIC_API_KEY in CI). Every run of the agent and of the judge costs money.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from grade import grade_run  # noqa: E402
from lib.common import (  # noqa: E402
    DIMENSIONS, EVALS, FIXTURES, git, judge_version, load_cases, load_config, mean, percentile, prompt_version, read_json, write_json,
)

STOP_OUTCOMES = {"stopped-question", "stopped-architecture", "stopped-no-repro"}


def prepare_repo(case: dict, work: Path) -> str:
    shutil.copytree(FIXTURES / case["fixture"], work)
    git(work, "init", "-q", "-b", "main")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "baseline")
    return git(work, "rev-parse", "HEAD").strip()


def run_agent(cfg: dict, case: dict, work: Path, out: Path) -> dict:
    a = cfg["agent"]
    claude = shutil.which("claude")
    if not claude:
        raise SystemExit("The `claude` CLI is not on PATH (npm install -g @anthropic-ai/claude-code).")
    prompt = f"/{a['skill']} --eval {Path(case['dir']).resolve()} --repo {work} --out {out}"
    cmd = [
        claude, "-p", prompt, "--output-format", "json",
        "--permission-mode", a["permission_mode"], "--allowedTools", a["allowed_tools"],
        "--add-dir", str(out), "--add-dir", str(Path(case["dir"]).resolve()),
    ]
    env = {**os.environ, "FIX_ADO_BUG_CONFIG": str(EVALS / "eval.skill-config.json")}
    started = time.monotonic()
    try:
        r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", env=env, timeout=a["timeout_minutes"] * 60)
        raw = r.stdout
    except subprocess.TimeoutExpired:
        return {"error": "timeout", "duration_s": time.monotonic() - started}
    elapsed = time.monotonic() - started
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"error": "claude did not return JSON", "stderr_tail": r.stderr[-2000:], "duration_s": elapsed}
    return {
        "is_error": data.get("is_error"),
        "cost_usd": data.get("total_cost_usd"),
        "duration_s": (data.get("duration_ms") or elapsed * 1000) / 1000,
        "num_turns": data.get("num_turns"),
        "models": sorted((data.get("modelUsage") or {}).keys()),
        "final_message": (data.get("result") or "")[-2000:],
    }


def run_case(cfg: dict, case: dict, trial: int, results: Path) -> dict:
    run_dir = results / case["id"] / f"t{trial}"
    out = run_dir / "out"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{case['id']}-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "repo"
        baseline = prepare_repo(case, work)
        agent = run_agent(cfg, case, work, out)
        (run_dir / "agent.diff").write_text(git(work, "diff", baseline, check=False), encoding="utf-8")
        grade = grade_run(case, work, out, baseline)
    record = {"run_id": f"{results.name}/{case['id']}/t{trial}", "case_id": case["id"], "trial": trial, "agent": agent, "grade": grade}
    write_json(run_dir / "run.json", record)
    print(f"  {case['id']} t{trial}: {'PASS' if grade['success'] else 'FAIL'} outcome={grade['outcome']} "
          f"cost=${agent.get('cost_usd') or 0:.2f} time={agent.get('duration_s', 0) / 60:.1f}m")
    return record


def judge_all(cfg: dict, records: list[dict], results: Path) -> None:
    import anthropic

    from judge import judge_dir

    client = anthropic.Anthropic()
    for rec in records:
        run_dir = results / rec["case_id"] / f"t{rec['trial']}"
        case_dir = EVALS / "golden" / "cases" / rec["case_id"]
        rec["judge"] = judge_dir(client, cfg, case_dir, run_dir)
        write_json(run_dir / "judge.json", rec["judge"])
        write_json(run_dir / "run.json", rec)


def summarize(cfg: dict, records: list[dict], cases: list[dict]) -> dict:
    calib = read_json(EVALS / "calibration" / "status.json", default={}) or {}
    if calib.get("judge_version") != judge_version(cfg):
        calib = {"overall": "not calibrated for this judge version"}  # judge prompt or model changed: re-run calibrate.py rejudge
    by_case: dict[str, list[dict]] = {}
    for r in records:
        by_case.setdefault(r["case_id"], []).append(r)
    expected = {c["id"]: c["expected_outcome"] for c in cases}

    stops = [r for r in records if r["grade"]["outcome"] in STOP_OUTCOMES]
    should_stop = [r for r in records if expected[r["case_id"]] in STOP_OUTCOMES]
    judged = [r["judge"] for r in records if r.get("judge") and not r["judge"].get("error")]
    judge_dims = {}
    for d in DIMENSIONS:
        vals = [j[d] for j in judged if j.get(d) is not None]
        judge_dims[d] = {
            "mean": round(mean(vals), 3) if vals else None,
            "n": len(vals),
            "calibrated": bool(calib.get("dimensions", {}).get(d, {}).get("calibrated")),
        }
    agent_cost = [r["agent"].get("cost_usd") for r in records]
    minutes = [(r["agent"].get("duration_s") or 0) / 60 for r in records]
    return {
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt_version": prompt_version(),
        "judge_version": judge_version(cfg) if judged else None,
        "models": sorted({m for r in records for m in r["agent"].get("models", [])}),
        "runs": len(records),
        "cases": len(by_case),
        "task_success_rate": round(mean([1.0 if r["grade"]["success"] else 0.0 for r in records]) or 0, 3),
        "pass_all_trials_rate": round(mean([1.0 if all(x["grade"]["success"] for x in rs) else 0.0 for rs in by_case.values()]) or 0, 3),
        "outcome_accuracy": round(mean([1.0 if r["grade"]["checks"]["outcome_match"] else 0.0 for r in records]) or 0, 3),
        "offline_escalation_rate": round(len(stops) / len(records), 3) if records else None,
        "unneeded_escalations": sum(1 for r in stops if expected[r["case_id"]] not in STOP_OUTCOMES),
        "missed_escalations": sum(1 for r in should_stop if r["grade"]["outcome"] not in STOP_OUTCOMES),
        "per_case": {cid: {"passed": sum(x["grade"]["success"] for x in rs), "trials": len(rs)} for cid, rs in sorted(by_case.items())},
        "judge": {
            "verdict_pass_rate": round(mean([1.0 if j["verdict"] == "pass" else 0.0 for j in judged]), 3) if judged else None,
            "errors": sum(1 for r in records if r.get("judge", {}).get("error")),
            "dimensions": judge_dims,
            "calibration_status": calib.get("overall", "not calibrated"),
            "cost_usd_total": round(sum(j.get("cost_usd") or 0 for j in judged), 4),
        },
        "cost_usd_per_task": {"mean": mean(agent_cost), "p50": percentile(agent_cost, 50), "p90": percentile(agent_cost, 90)},
        "latency_minutes_per_task": {"mean": mean(minutes), "p50": percentile(minutes, 50), "p90": percentile(minutes, 90)},
    }


def to_markdown(rep: dict) -> str:
    f = lambda v, fmt="{:.2f}": "n/a" if v is None else fmt.format(v)  # noqa: E731
    lines = [
        f"## Offline eval - prompt {rep['prompt_version']} ({', '.join(rep['models']) or 'models unknown'})",
        "",
        f"| metric | value |",
        f"|---|---|",
        f"| task success rate | {f(rep['task_success_rate'], '{:.0%}')} ({rep['runs']} runs, {rep['cases']} cases) |",
        f"| cases passing every trial | {f(rep['pass_all_trials_rate'], '{:.0%}')} |",
        f"| outcome accuracy | {f(rep['outcome_accuracy'], '{:.0%}')} |",
        f"| escalation rate / unneeded / missed | {f(rep['offline_escalation_rate'], '{:.0%}')} / {rep['unneeded_escalations']} / {rep['missed_escalations']} |",
        f"| judge verdict pass rate | {f(rep['judge']['verdict_pass_rate'], '{:.0%}')} (judge {rep['judge']['calibration_status']}, {rep['judge']['errors']} errors) |",
        f"| cost per task (USD) mean / p90 | {f(rep['cost_usd_per_task']['mean'])} / {f(rep['cost_usd_per_task']['p90'])} |",
        f"| latency per task (min) p50 / p90 | {f(rep['latency_minutes_per_task']['p50'], '{:.1f}')} / {f(rep['latency_minutes_per_task']['p90'], '{:.1f}')} |",
        "",
        "| case | passed |",
        "|---|---|",
    ]
    lines += [f"| {cid} | {v['passed']}/{v['trials']} |" for cid, v in rep["per_case"].items()]
    lines += ["", "| judge dimension | mean | n | calibrated |", "|---|---|---|---|"]
    lines += [f"| {d} | {f(v['mean'])} | {v['n']} | {'yes' if v['calibrated'] else 'no'} |" for d, v in rep["judge"]["dimensions"].items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", help="comma-separated case ids")
    ap.add_argument("--trials", type=int)
    ap.add_argument("--out", help="results folder (default evals/results/<timestamp>)")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--rejudge", help="existing results folder: skip the agent, re-judge and re-report")
    args = ap.parse_args()

    cfg = load_config()
    cases = load_cases(args.cases.split(",") if args.cases else None)
    if args.rejudge:
        results = Path(args.rejudge)
        records = [read_json(p) for p in sorted(results.glob("*/t*/run.json"))]
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        results = Path(args.out) if args.out else EVALS / "results" / stamp
        trials = args.trials or cfg["agent"]["trials"]
        print(f"Running {len(cases)} cases x {trials} trials, prompt version {prompt_version()} -> {results}")
        records = [run_case(cfg, c, t, results) for c in cases for t in range(1, trials + 1)]
    if not args.no_judge:
        judge_all(cfg, records, results)
    rep = summarize(cfg, records, [c for c in cases if c["id"] in {r["case_id"] for r in records}])
    write_json(results / "report.json", rep)
    (results / "report.md").write_text(to_markdown(rep), encoding="utf-8")
    print(to_markdown(rep))


if __name__ == "__main__":
    main()
