"""Regression gate: compares a new offline report with the committed baseline and fails on a regression.

  python evals/compare_baseline.py evals/results/<run>/report.json            # gate (exit 1 on regression)
  python evals/compare_baseline.py evals/results/<run>/report.json --update   # accept it as the new baseline

Gates (thresholds in eval.config.json -> regression_gates): task success, outcome accuracy, any case that passed every
trial before and now passes none, judge means on calibrated dimensions only, cost per task, p90 latency.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.common import EVALS, load_config, read_json, write_json  # noqa: E402

BASELINE = EVALS / "baseline.json"


def compare(cur: dict, base: dict, gates: dict) -> tuple[list[str], list[str]]:
    failures, info = [], []

    def drop(name: str, key: str, limit: float):
        b, c = base.get(key), cur.get(key)
        if b is None or c is None:
            return
        line = f"{name}: {b:.0%} -> {c:.0%}"
        (failures if b - c > limit else info).append(line)

    drop("task success rate", "task_success_rate", gates["max_task_success_drop"])
    drop("outcome accuracy", "outcome_accuracy", gates["max_outcome_accuracy_drop"])

    if gates.get("fail_on_newly_broken_case"):
        for cid, b in (base.get("per_case") or {}).items():
            c = (cur.get("per_case") or {}).get(cid)
            if c and b["passed"] == b["trials"] and c["passed"] == 0:
                failures.append(f"case {cid} passed {b['passed']}/{b['trials']} before, now 0/{c['trials']}")

    bdims = (base.get("judge") or {}).get("dimensions") or {}
    for d, c in ((cur.get("judge") or {}).get("dimensions") or {}).items():
        b = bdims.get(d) or {}
        if not (c.get("calibrated") and b.get("mean") is not None and c.get("mean") is not None):
            continue
        line = f"judge {d}: {b['mean']:.2f} -> {c['mean']:.2f}"
        (failures if b["mean"] - c["mean"] > gates["max_judge_mean_drop"] else info).append(line)

    def rise(name: str, section: str, stat: str, limit: float):
        b = (base.get(section) or {}).get(stat)
        c = (cur.get(section) or {}).get(stat)
        if not b or c is None:
            return
        line = f"{name}: {b:.2f} -> {c:.2f} ({(c - b) / b:+.0%})"
        (failures if (c - b) / b > limit else info).append(line)

    rise("cost per task (USD, mean)", "cost_usd_per_task", "mean", gates["max_cost_increase_ratio"])
    rise("latency per task (min, p90)", "latency_minutes_per_task", "p90", gates["max_latency_p90_increase_ratio"])
    return failures, info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--update", action="store_true")
    args = ap.parse_args()
    cur = read_json(Path(args.report))
    if cur is None:
        raise SystemExit(f"Cannot read {args.report}")
    if args.update:
        write_json(BASELINE, cur)
        print(f"Baseline updated to prompt version {cur['prompt_version']}.")
        return

    base = read_json(BASELINE, default={}) or {}
    out = [f"### Regression check: prompt {base.get('prompt_version', 'none')} -> {cur['prompt_version']}"]
    if base.get("task_success_rate") is None:
        out.append("No baseline yet: nothing to compare. Accept this run with `--update` once it looks right.")
        failures = []
    else:
        failures, info = compare(cur, base, load_config()["regression_gates"])
        out += [f"- FAIL {x}" for x in failures] + [f"- ok {x}" for x in info]
        out.append("**Regression detected.**" if failures else "No regression.")
    text = "\n".join(out) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
