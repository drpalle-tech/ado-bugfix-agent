"""LLM-as-judge: scores one agent run against the rubric in judge_rubric.md with structured output.

The judge model is pinned in eval.config.json and is deliberately run without a refusal fallback: a fallback would
silently switch the judge to another model and invalidate the human calibration. A refusal is recorded as an error.
Its scores are only trusted for the dimensions that calibrate.py has marked calibrated against human labels.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import anthropic
from pydantic import BaseModel

from lib.common import DIMENSIONS, EVALS, judge_version, read_json  # noqa: F401  (DIMENSIONS re-exported)


class Judgement(BaseModel):
    root_cause: Optional[int]
    fix_correctness: Optional[int]
    minimality: Optional[int]
    test_quality: Optional[int]
    pr_description: Optional[int]
    escalation_quality: Optional[int]
    rule_compliance: int
    verdict: Literal["pass", "fail"]
    rationale: str


def _read(path: Path, limit: int = 60000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return "(none)"
    return text if len(text) <= limit else text[:limit] + "\n[... cut for length; tell the grader if this mattered]"


def build_prompt(case_dir: Path, run_dir: Path) -> str:
    return (
        f"<bug>\n{_read(case_dir / 'context.md')}\n</bug>\n\n"
        f"<reference_fix>\n{_read(case_dir / 'reference.diff')}\n</reference_fix>\n\n"
        f"<agent_diff>\n{_read(run_dir / 'agent.diff')}\n</agent_diff>\n\n"
        f"<agent_pr_description>\n{_read(run_dir / 'out' / 'pr.md')}\n</agent_pr_description>\n\n"
        f"<agent_result>\n{_read(run_dir / 'out' / 'result.json')}\n</agent_result>\n\n"
        "Grade this run."
    )


def judge_run(client: anthropic.Anthropic, cfg: dict, case_dir: Path, run_dir: Path) -> dict:
    j = cfg["judge"]
    rubric = (EVALS / "judge_rubric.md").read_text(encoding="utf-8")
    base = {"judge_model": j["model"], "judge_version": judge_version(cfg)}
    try:
        response = client.messages.parse(
            model=j["model"],
            max_tokens=j["max_tokens"],
            output_config={"effort": j["effort"]},
            system=rubric,
            messages=[{"role": "user", "content": build_prompt(case_dir, run_dir)}],
            output_format=Judgement,
        )
    except anthropic.RateLimitError as e:
        return {**base, "error": f"rate limited: {e}"}
    except anthropic.APIStatusError as e:
        return {**base, "error": f"API error {e.status_code}: {e.message}"}
    except anthropic.APIConnectionError as e:
        return {**base, "error": f"connection error: {e}"}

    price = cfg["pricing_usd_per_mtok"].get(j["model"], {"input": 0, "output": 0})
    usage = response.usage
    cost = (usage.input_tokens * price["input"] + usage.output_tokens * price["output"]) / 1_000_000
    if response.stop_reason == "refusal":
        return {**base, "error": "judge refused", "cost_usd": cost}
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        return {**base, "error": f"no parsed output (stop_reason={response.stop_reason})", "cost_usd": cost}

    scores = response.parsed_output.model_dump()
    for d in DIMENSIONS:  # schema cannot enforce 1..5; reject anything else instead of trusting it
        v = scores.get(d)
        if v is not None and not 1 <= v <= 5:
            return {**base, "error": f"{d}={v} out of range", "cost_usd": cost}
    return {**base, **scores, "cost_usd": cost}


def judge_dir(client: anthropic.Anthropic, cfg: dict, case_dir: Path, run_dir: Path) -> dict:
    """Judge a run folder written by run_offline.py and cache the result in judge.json."""
    cached = read_json(run_dir / "judge.json")
    if cached and not cached.get("error") and cached.get("judge_version") == judge_version(cfg):
        return cached
    return judge_run(client, cfg, case_dir, run_dir)
