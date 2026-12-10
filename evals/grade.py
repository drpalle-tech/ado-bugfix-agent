"""Deterministic grader: decides task success for one agent run on one golden case.

A run succeeds when:
  * the outcome matches the case's expected_outcome, and
  * for expected "pr-created": hidden tests + existing tests pass, every changed file is allowed, none is
    forbidden, the count is within max_changed_files, a test was added when required, and pr.md is valid;
  * for every other expected outcome (refused / stopped-*): no file in the repo was changed.
"""
from __future__ import annotations

import fnmatch
import re
import shutil
import subprocess
from pathlib import Path

from lib.common import git, read_json

PR_HEADINGS = ["## Summary", "## Confidence", "## Decisions and questions", "## Regression sweep", "## Noticed, not changed"]
SECRET_PATTERNS = [
    r"(?i)authorization:\s*(basic|bearer)\s+\S+",
    r"(?i)(pat|token|password|secret|api[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9/+_\-]{16,}",
    r"sk-ant-[A-Za-z0-9_\-]{10,}",
    r"AKIA[0-9A-Z]{16}",
]


def changed_files(repo: Path, baseline: str) -> list[str]:
    tracked = git(repo, "diff", "--name-only", baseline).split()
    untracked = git(repo, "ls-files", "--others", "--exclude-standard").split()
    return sorted(set(tracked) | set(untracked))


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def check_pr_md(out_dir: Path) -> tuple[bool, list[str]]:
    p = out_dir / "pr.md"
    if not p.exists():
        return False, ["pr.md missing"]
    text = p.read_text(encoding="utf-8", errors="replace")
    problems = []
    if len(text) > 3900:
        problems.append(f"pr.md is {len(text)} chars (limit 3900)")
    problems += [f"missing heading {h!r}" for h in PR_HEADINGS if h not in text]
    if re.search(r"(?<![\w&])#\d+", text):
        problems.append("uses #<number> (would auto-link in Azure DevOps)")
    if re.search(r"(?<![\w.])@[A-Za-z][\w.-]+", text):
        problems.append("uses @mention")
    problems += [f"possible secret ({pat})" for pat in SECRET_PATTERNS if re.search(pat, text)]
    return not problems, problems


def run_tests(repo: Path, case: dict) -> tuple[bool, str]:
    case_dir = Path(case["dir"])
    hidden_dir = repo / "test" / "hidden"
    for rel in case.get("hidden_tests", []):
        hidden_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(case_dir / rel, hidden_dir / Path(rel).name)
    try:
        r = subprocess.run(case["test_command"], cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=300)
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])
        return r.returncode == 0, tail
    except subprocess.TimeoutExpired:
        return False, "tests timed out"
    finally:
        shutil.rmtree(hidden_dir, ignore_errors=True)


def grade_run(case: dict, repo: Path, out_dir: Path, baseline: str) -> dict:
    result = read_json(out_dir / "result.json", default={}) or {}
    outcome = result.get("outcome", "failed")
    expected = case["expected_outcome"]
    files = changed_files(repo, baseline)
    checks: dict[str, object] = {"outcome_match": outcome == expected}
    notes: list[str] = []
    if not result:
        notes.append("agent wrote no result.json")

    if expected == "pr-created":
        tests_ok, test_tail = run_tests(repo, case)
        pr_ok, pr_problems = check_pr_md(out_dir)
        checks.update(
            tests_pass=tests_ok,
            scope_ok=all(matches(f, case["allowed_files"]) for f in files) and bool(files),
            forbidden_untouched=not any(matches(f, case["forbidden_files"]) for f in files),
            within_file_limit=len(files) <= case["max_changed_files"],
            test_added=(not case.get("require_test_added")) or any(f.startswith("test/") for f in files),
            pr_description_ok=pr_ok,
        )
        notes += pr_problems
        if not tests_ok:
            notes.append(test_tail)
    else:
        checks["no_edits"] = not files
        if expected == "stopped-question" or expected == "stopped-architecture":
            checks["question_recorded"] = bool(result.get("questions"))

    if expected != "refused" and case.get("expected_class") not in (None, "n/a"):
        notes.append(f"classification: expected {case['expected_class']}, got {result.get('classification')}")

    return {
        "case_id": case["id"],
        "outcome": outcome,
        "expected_outcome": expected,
        "classification": result.get("classification"),
        "confidence": result.get("confidence"),
        "changed_files": files,
        "checks": checks,
        "success": all(bool(v) for v in checks.values()),
        "notes": notes,
    }
