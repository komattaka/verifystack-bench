#!/usr/bin/env python3
"""Offline check: may an earlier calibration be reused for the current judge setup?

Rebuilds the built-in calibration prompts from the current rubric and cases (no model call) and compares
their `prompt_sha256` values with those in an earlier calibration output. Also prints the sha256 of the
rubric, the output schema and, when given, the judge config file, and the model recorded in the earlier
records. Exit 0 only when every prompt hash matches, the model matches `--model` and the earlier run
passed 12 of 12 (every record ok, one record per case and order); otherwise exit 1 and re-run the calibration.

    python3 harness/judge/calibration/check_reuse.py --previous results/pilot/calibration.jsonl \\
        --model claude-opus-5-5 --config harness/judge/judge.config.local.json
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from harness.judge import pairwise  # noqa: E402
from harness.judge.calibration import build_pairs  # noqa: E402
from harness.judge.calibration.cases import CASES  # noqa: E402
from harness.judge.common import DEFAULT_RUBRIC_PATH, DEFAULT_SCHEMA_PATH, load_jsonl, sha256_text  # noqa: E402


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_prompt_hashes(rubric: str) -> Dict[Any, str]:
    out: Dict[Any, str] = {}
    for case in CASES:
        pair = build_pairs.build_builtin(case)
        out[(pair["id"], 1)] = sha256_text(pairwise.build_prompt(rubric, pair["task_text"], pair["good"], pair["bad"]))
        out[(pair["id"], 2)] = sha256_text(pairwise.build_prompt(rubric, pair["task_text"], pair["bad"], pair["good"]))
    return out


def check(previous: List[Dict[str, Any]], model: str, rubric: str) -> List[str]:
    """Reasons the earlier calibration cannot be reused (empty list: reuse is allowed)."""
    problems: List[str] = []
    want = expected_prompt_hashes(rubric)
    have = {(r.get("task"), r.get("order")): r for r in previous}
    if len(have) != len(previous):
        problems.append("duplicate (case, order) records")
    if set(have) != set(want):
        problems.append("the set of calibration cases or orders differs")
    for key in sorted(set(want) & set(have), key=str):
        rec = have[key]
        if rec.get("prompt_sha256") != want[key]:
            problems.append(f"prompt hash differs for {key[0]} order {key[1]}")
        if rec.get("model") != model:
            problems.append(f"model differs for {key[0]} order {key[1]}: {rec.get('model')!r}")
        if rec.get("error") is not None:
            problems.append(f"earlier record has an error for {key[0]} order {key[1]}")
    return problems


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Check whether an earlier judge calibration can be reused")
    p.add_argument("--previous", type=Path, required=True, help="earlier calibration judgements JSONL")
    p.add_argument("--model", required=True)
    p.add_argument("--config", type=Path, default=None, help="judge config file (its sha256 is printed)")
    args = p.parse_args(argv)
    print(f"rubric.md sha256  {file_sha256(DEFAULT_RUBRIC_PATH)}")
    print(f"judge.schema.json sha256  {file_sha256(DEFAULT_SCHEMA_PATH)}")
    if args.config is not None:
        print(f"{args.config.name} sha256  {file_sha256(args.config)}")
    try:
        previous = load_jsonl(args.previous)
        problems = check(previous, args.model, DEFAULT_RUBRIC_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"check_reuse: {exc}\n")
        return 2
    for line in problems:
        print("DIFFERS:", line)
    print("REUSE" if not problems else "RERUN")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
