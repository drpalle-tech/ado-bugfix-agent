"""Human calibration of the LLM judge.

  python evals/calibrate.py sample --results evals/results/<run> [--n 20]
      Copies a stratified sample of judged runs into evals/calibration/sample/ (artifacts only), stores the judge's
      scores separately in calibration/judge_scores.jsonl, and writes calibration/to_label.csv for human raters.
      Raters must not open judge_scores.jsonl before labelling (blind labelling).

  python evals/calibrate.py score
      Compares calibration/human_labels.csv with the judge's scores and writes calibration/status.json:
      per dimension exact agreement, within-one agreement, quadratic weighted Cohen's kappa, and human-vs-human kappa
      (the ceiling) when two raters labelled the same run. A dimension is "calibrated" only when it meets the
      thresholds in eval.config.json. run_offline.py and compare_baseline.py trust only calibrated dimensions.

  python evals/calibrate.py rejudge
      Re-runs the current judge (prompt + model) on the committed sample and scores again. CI runs this whenever the
      judge rubric or judge model changes, so a judge change cannot silently move the scores.
"""
from __future__ import annotations

import argparse
import csv
import random
import shutil
import statistics
import sys
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.common import DIMENSIONS, EVALS, judge_version, load_config, read_json, write_json  # noqa: E402

CAL = EVALS / "calibration"
SAMPLE = CAL / "sample"
JUDGE_SCORES = CAL / "judge_scores.jsonl"
LABELS = CAL / "human_labels.csv"
FIELDS = ["run_id", "rater", *DIMENSIONS, "verdict", "notes"]


def weighted_kappa(a: list[int], b: list[int], k: int = 5) -> float | None:
    """Quadratic weighted Cohen's kappa for paired ratings on a 1..k scale."""
    n = len(a)
    if n == 0:
        return None
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[x - 1][y - 1] += 1
    ra = [sum(row) for row in obs]
    rb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ra[i] * rb[j] / n
    return None if den == 0 else round(1 - num / den, 3)


def safe_id(run_id: str) -> str:
    return run_id.replace("/", "__")


def cmd_sample(args) -> None:
    results = Path(args.results)
    runs = [read_json(p) for p in sorted(results.glob("*/t*/run.json"))]
    runs = [r for r in runs if r.get("judge") and not r["judge"].get("error")]
    if not runs:
        raise SystemExit("No judged runs in that folder. Run run_offline.py without --no-judge first.")
    rng = random.Random(args.seed)
    passes = [r for r in runs if r["judge"]["verdict"] == "pass"]
    fails = [r for r in runs if r["judge"]["verdict"] == "fail"]
    rng.shuffle(passes), rng.shuffle(fails)
    half = args.n // 2
    picked = fails[:half] + passes[: args.n - min(half, len(fails))]
    picked = picked[: args.n]

    SAMPLE.mkdir(parents=True, exist_ok=True)
    existing = {line for line in JUDGE_SCORES.read_text(encoding="utf-8").splitlines()} if JUDGE_SCORES.exists() else set()
    with JUDGE_SCORES.open("a", encoding="utf-8") as js:
        for r in picked:
            src = results / r["case_id"] / f"t{r['trial']}"
            dst = SAMPLE / safe_id(r["run_id"])
            if dst.exists():
                continue
            (dst / "out").mkdir(parents=True)
            case_dir = EVALS / "golden" / "cases" / r["case_id"]
            for name in ("context.md", "reference.diff"):
                if (case_dir / name).exists():
                    shutil.copy(case_dir / name, dst / name)
            shutil.copy(src / "agent.diff", dst / "agent.diff")
            for name in ("pr.md", "result.json"):
                if (src / "out" / name).exists():
                    shutil.copy(src / "out" / name, dst / "out" / name)
            line = __import__("json").dumps({"run_id": r["run_id"], **r["judge"]})
            if line not in existing:
                js.write(line + "\n")

    with (CAL / "to_label.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in picked:
            w.writerow({"run_id": r["run_id"]})
    print(f"Sampled {len(picked)} runs into {SAMPLE}. Give raters calibration/to_label.csv and the rubric "
          f"(evals/judge_rubric.md); append their rows to calibration/human_labels.csv. Leave a cell empty for n/a.")


def load_labels() -> dict[str, list[dict]]:
    if not LABELS.exists():
        return {}
    out: dict[str, list[dict]] = {}
    with LABELS.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("run_id") and not row["run_id"].startswith("#"):
                out.setdefault(row["run_id"], []).append(row)
    return out


def load_judge() -> dict[str, dict]:
    import json

    if not JUDGE_SCORES.exists():
        return {}
    rows = [json.loads(line) for line in JUDGE_SCORES.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["run_id"]: r for r in rows}  # last one wins (rejudge appends a newer version)


def as_int(v) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def cmd_score(_args=None) -> dict:
    cfg = load_config()
    th = cfg["calibration"]
    labels, judged = load_labels(), load_judge()
    shared = [rid for rid in labels if rid in judged and not judged[rid].get("error")]
    dims = {}
    for d in DIMENSIONS:
        h, j = [], []
        hh_a, hh_b = [], []
        for rid in shared:
            vals = [as_int(r.get(d)) for r in labels[rid]]
            vals = [v for v in vals if v is not None]
            jv = judged[rid].get(d)
            if vals and jv is not None:
                h.append(round(statistics.median(vals)))
                j.append(int(jv))
            for x, y in combinations(vals, 2):
                hh_a.append(x), hh_b.append(y)
        n = len(h)
        exact = round(sum(x == y for x, y in zip(h, j)) / n, 3) if n else None
        within = round(sum(abs(x - y) <= 1 for x, y in zip(h, j)) / n, 3) if n else None
        kappa = weighted_kappa(h, j)
        dims[d] = {
            "n": n, "exact": exact, "within_one": within, "weighted_kappa": kappa,
            "human_human_kappa": weighted_kappa(hh_a, hh_b),
            "calibrated": bool(n >= th["min_samples"] and kappa is not None and kappa >= th["min_weighted_kappa"]
                               and within is not None and within >= th["min_within_one"]),
        }
    verdict_pairs = [(statistics.mode([r["verdict"].strip().lower() for r in labels[rid] if r.get("verdict")]), judged[rid]["verdict"])
                     for rid in shared if any(r.get("verdict") for r in labels[rid])]
    verdict_agreement = round(sum(a == b for a, b in verdict_pairs) / len(verdict_pairs), 3) if verdict_pairs else None
    n_cal = sum(v["calibrated"] for v in dims.values())
    verdict_ok = verdict_agreement is not None and verdict_agreement >= th["min_verdict_agreement"]
    overall = "calibrated" if n_cal == len(DIMENSIONS) and verdict_ok else ("partially calibrated" if n_cal else "not calibrated")
    versions = {judged[rid].get("judge_version") for rid in shared}
    status = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "judge_version": versions.pop() if len(versions) == 1 else None,
        "labelled_runs": len(shared),
        "verdict_agreement": verdict_agreement,
        "verdict_calibrated": verdict_ok,
        "overall": overall,
        "dimensions": dims,
    }
    write_json(CAL / "status.json", status)
    print(f"Judge {overall}: {n_cal}/{len(DIMENSIONS)} dimensions, verdict agreement {verdict_agreement}, {len(shared)} labelled runs")
    for d, v in dims.items():
        print(f"  {d:20} n={v['n']:3} exact={v['exact']} within1={v['within_one']} kappa={v['weighted_kappa']} "
              f"human-human={v['human_human_kappa']} {'OK' if v['calibrated'] else '--'}")
    return status


def cmd_rejudge(args) -> None:
    import json

    import anthropic

    from judge import judge_run

    cfg = load_config()
    client = anthropic.Anthropic()
    dirs = sorted(p for p in SAMPLE.iterdir() if p.is_dir()) if SAMPLE.exists() else []
    if not dirs:
        print("No calibration sample yet; nothing to re-judge.")
        return
    with JUDGE_SCORES.open("a", encoding="utf-8") as js:
        for d in dirs:
            res = judge_run(client, cfg, d, d)
            js.write(json.dumps({"run_id": d.name.replace("__", "/"), **res}) + "\n")
    status = cmd_score()
    if args.check and status["judge_version"] == judge_version(cfg) and status["labelled_runs"] >= cfg["calibration"]["min_samples"]:
        if status["overall"] == "not calibrated":
            raise SystemExit("The changed judge no longer agrees with the human labels on any dimension.")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--results", required=True)
    s.add_argument("--n", type=int, default=20)
    s.add_argument("--seed", type=int, default=7)
    sub.add_parser("score")
    r = sub.add_parser("rejudge")
    r.add_argument("--check", action="store_true", help="exit non-zero if the judge lost calibration")
    args = ap.parse_args()
    {"sample": cmd_sample, "score": cmd_score, "rejudge": cmd_rejudge}[args.cmd](args)


if __name__ == "__main__":
    main()
