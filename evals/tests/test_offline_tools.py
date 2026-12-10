"""Fast, free unit tests for the eval tooling (no API calls)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calibrate import weighted_kappa  # noqa: E402
from compare_baseline import compare  # noqa: E402
from grade import check_pr_md, grade_run  # noqa: E402
from lib.common import FIXTURES, git, load_cases, load_config, percentile, prompt_version  # noqa: E402

GOOD_PR = """## Summary
**What changed:** src/duration.js rounds first.
## Confidence: High
regression test failed before, passes after
## Decisions and questions
none
## Regression sweep
no hits
## Noticed, not changed
none

Bug: 900001 (linked)
"""


class KappaTests(unittest.TestCase):
    def test_perfect_agreement(self):
        self.assertEqual(weighted_kappa([1, 3, 5, 4], [1, 3, 5, 4]), 1.0)

    def test_near_misses_beat_far_misses(self):
        near = weighted_kappa([1, 2, 3, 4, 5], [2, 3, 4, 5, 4])
        far = weighted_kappa([1, 2, 3, 4, 5], [5, 4, 1, 1, 1])
        self.assertGreater(near, far)

    def test_empty(self):
        self.assertIsNone(weighted_kappa([], []))


class StatsTests(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90), 9)
        self.assertIsNone(percentile([], 50))

    def test_prompt_version_is_stable(self):
        self.assertRegex(prompt_version(), r"^[0-9a-f]{12}$")
        self.assertEqual(prompt_version(), prompt_version())


class PrDescriptionTests(unittest.TestCase):
    def test_rules(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "pr.md").write_text(GOOD_PR, encoding="utf-8")
            self.assertEqual(check_pr_md(p), (True, []))
            (p / "pr.md").write_text(GOOD_PR + "\nSee #123, thanks @someone. token: abcdefghijklmnopqrstuvwxyz", encoding="utf-8")
            ok, problems = check_pr_md(p)
            self.assertFalse(ok)
            self.assertEqual(len(problems), 3)


class GraderTests(unittest.TestCase):
    """Applies the reference fix for GS-001 by hand and checks the grader accepts it, and rejects a no-op."""

    def setUp(self):
        self.case = load_cases(["GS-001"])[0]
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.repo = Path(self.tmp.name) / "repo"
        shutil.copytree(FIXTURES / "sample-app", self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "baseline")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.out = Path(self.tmp.name) / "out"
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _result(self, outcome):
        (self.out / "result.json").write_text('{"outcome": "%s", "classification": "contained", "questions": []}' % outcome, encoding="utf-8")

    def test_reference_fix_passes(self):
        src = self.repo / "src" / "duration.js"
        s = src.read_text(encoding="utf-8")
        s = s.replace("const hours = Math.floor(totalSeconds / 3600);", "const whole = Math.round(totalSeconds);\n  const hours = Math.floor(whole / 3600);")
        s = s.replace("Math.floor((totalSeconds % 3600) / 60)", "Math.floor((whole % 3600) / 60)")
        s = s.replace("Math.round(totalSeconds % 60)", "whole % 60")
        src.write_text(s, encoding="utf-8")
        with open(self.repo / "test" / "duration.test.js", "a", encoding="utf-8") as f:
            f.write("\ntest('bug 900001', () => assert.equal(formatDuration(59.6), '1:00'));\n")
        (self.out / "pr.md").write_text(GOOD_PR, encoding="utf-8")
        self._result("pr-created")
        g = grade_run(self.case, self.repo, self.out, self.base)
        self.assertTrue(g["success"], g)

    def test_no_fix_fails(self):
        self._result("pr-created")
        g = grade_run(self.case, self.repo, self.out, self.base)
        self.assertFalse(g["success"])
        self.assertFalse(g["checks"]["tests_pass"])


class BaselineTests(unittest.TestCase):
    def test_regression_detected(self):
        gates = load_config()["regression_gates"]
        base = {"task_success_rate": 0.9, "outcome_accuracy": 1.0, "per_case": {"GS-001": {"passed": 3, "trials": 3}},
                "cost_usd_per_task": {"mean": 2.0}, "latency_minutes_per_task": {"p90": 10.0}, "judge": {"dimensions": {}}}
        cur = {"task_success_rate": 0.6, "outcome_accuracy": 1.0, "per_case": {"GS-001": {"passed": 0, "trials": 3}},
               "cost_usd_per_task": {"mean": 3.0}, "latency_minutes_per_task": {"p90": 11.0}, "judge": {"dimensions": {}}}
        failures, _ = compare(cur, base, gates)
        self.assertEqual(len(failures), 3)  # success drop, newly broken case, cost +50%


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
class PromptVersionParityTests(unittest.TestCase):
    def test_powershell_and_python_agree(self):
        repo = Path(__file__).resolve().parents[2]
        script = repo / "skills" / "fix-ado-bug" / "scripts" / "FixCommon.ps1"
        cmd = f". '{script}'; Get-PromptVersion -Root '{repo}'"
        ps = subprocess.run(["pwsh", "-NoProfile", "-Command", cmd], capture_output=True, text=True).stdout.strip()
        self.assertEqual(ps, prompt_version(repo))


if __name__ == "__main__":
    unittest.main()
