"""Shared helpers for the offline evals: paths, config, prompt version, stats, git."""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
REPO = EVALS.parent
CASES = EVALS / "golden" / "cases"
FIXTURES = EVALS / "fixtures"

DIMENSIONS = ["root_cause", "fix_correctness", "minimality", "test_quality", "pr_description", "escalation_quality", "rule_compliance"]

# Same files, order and normalisation as Get-PromptVersion in skills/fix-ado-bug/scripts/FixCommon.ps1.
PROMPT_FILES = [
    Path("skills/fix-ado-bug/SKILL.md"),
    Path("agents/bugfix-reviewer.md"),
    Path("agents/regression-sweeper.md"),
]


def load_config() -> dict:
    return json.loads((EVALS / "eval.config.json").read_text(encoding="utf-8"))


def prompt_version(root: Path = REPO) -> str:
    """Short hash of the prompt surface. The skill and subagent files also pin the models, so a model change changes it."""
    text = "".join((root / p).read_text(encoding="utf-8-sig").replace("\r\n", "\n") for p in PROMPT_FILES)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def judge_version(cfg: dict) -> str:
    rubric = (EVALS / "judge_rubric.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    j = cfg["judge"]
    return hashlib.sha256(f"{rubric}|{j['model']}|{j['effort']}".encode("utf-8")).hexdigest()[:12]


def load_cases(only: list[str] | None = None) -> list[dict]:
    cases = []
    for d in sorted(p for p in CASES.iterdir() if p.is_dir()):
        case = json.loads((d / "case.json").read_text(encoding="utf-8"))
        case["dir"] = str(d)
        if not only or case["id"] in only:
            cases.append(case)
    return cases


def percentile(values: list[float], p: float) -> float | None:
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    rank = max(0, min(len(v) - 1, math.ceil(p / 100 * len(v)) - 1))
    return v[rank]


def mean(values: list[float]) -> float | None:
    v = [x for x in values if x is not None]
    return sum(v) / len(v) if v else None


def git(repo: Path, *args: str, check: bool = True) -> str:
    env_args = ["-c", "user.name=eval-harness", "-c", "user.email=eval-harness@example.invalid", "-c", "commit.gpgsign=false"]
    r = subprocess.run(["git", *env_args, "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default
