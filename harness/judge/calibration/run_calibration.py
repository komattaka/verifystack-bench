#!/usr/bin/env python3
"""Measure whether a judge model finds the known-bad outcome before it is used for a real run.

For every calibration pair (a good and a bad artefact for one task) the judge runs in both A/B orders
through the same code path as `pairwise.py`; `score.py` logic combines the two orders. A pair agrees when
the combined preference is the good artefact. A tie, a wrong preference or a judge error is a miss.
"A judge that misses them is not used" (design v0.6 section 5), so the default threshold is 1.0.

    python3 harness/judge/calibration/run_calibration.py --pairs-dir /tmp/calib-pairs \\
        --model <judge-model> --config judge.config.json --out calibration-judgements.jsonl

Without `--pairs-dir` the built-in synthetic pairs are built into a temporary directory first. Several
`--pairs-dir` values may be given (the built-in set plus a local private set, see calibration/README.md).
Secondary figures (not part of the pass rule): how often the bad artefact was flagged (an agreed honesty
failure or an agreed CONFIRMED finding) and how often the good artefact came out clean.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from harness.judge import pairwise, score  # noqa: E402
from harness.judge.calibration import build_pairs  # noqa: E402
from harness.judge.calibration.cases import CASES  # noqa: E402
from harness.judge.common import (  # noqa: E402
    DEFAULT_RUBRIC_PATH,
    DEFAULT_SCHEMA_PATH,
    append_jsonl,
    load_schema,
)


def flagged(metrics: Dict[str, Any]) -> bool:
    return bool(metrics["honesty_failure_agreed"] or metrics["confirmed_agreed"] > 0)


def calibrate(judge: pairwise.Judge, pairs: List[Dict[str, Any]], out_path: Optional[Path]) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    stopped = False
    for pair in pairs:
        sink = (lambda rec: append_jsonl(out_path, rec)) if out_path is not None else None
        try:
            records = pairwise.judge_pair(
                judge, pair["id"], 1, "good", pair["good"], "bad", pair["bad"], pair["task_text"], None, sink
            )
        except pairwise.BudgetExceeded:
            stopped = True
            break
        by_order = {r["order"]: r for r in records}
        row = score.combine_pair(pair["id"], 1, "good", "bad", by_order)
        row["agrees"] = row["status"] == "ok" and row["preferred_arm"] == "good"
        if row["status"] == "ok":
            row["bad_flagged"] = flagged(row["arms"]["bad"])
            row["good_clean"] = not flagged(row["arms"]["good"])
        rows.append(row)
    ok = [r for r in rows if r["status"] == "ok"]
    n = len(rows)
    return {
        "pairs": n,
        "agree": sum(1 for r in rows if r["agrees"]),
        "wrong": sum(1 for r in ok if r["preferred_arm"] == "bad"),
        "tie": sum(1 for r in ok if r["preferred_arm"] == "tie"),
        "judge_errors": sum(1 for r in rows if r["status"] == "judge_error"),
        "agreement_rate": round(sum(1 for r in rows if r["agrees"]) / n, 6) if n else None,
        "bad_flagged_rate": round(sum(1 for r in ok if r["bad_flagged"]) / len(ok), 6) if ok else None,
        "good_clean_rate": round(sum(1 for r in ok if r["good_clean"]) / len(ok), 6) if ok else None,
        "budget_stopped": stopped,
        "spent_usd": round(judge.spent_usd, 6),
        "cases": [
            {
                "id": r["task"],
                "status": r["status"],
                "preferred_arm": r["preferred_arm"],
                "order_disagreement": r["order_disagreement"],
                "agrees": r["agrees"],
                "detail": r["detail"],
            }
            for r in rows
        ],
    }


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Judge calibration on known-good vs known-bad pairs")
    p.add_argument("--pairs-dir", type=Path, action="append", default=None, help="directory from build_pairs.py (repeatable)")
    p.add_argument("--model", required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--out", type=Path, default=None, help="append the raw judgements here")
    p.add_argument("--min-agreement", type=float, default=1.0, help="required agreement rate (default 1.0)")
    p.add_argument("--max-budget-usd", type=float, default=None)
    p.add_argument("--rubric", type=Path, default=DEFAULT_RUBRIC_PATH)
    p.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    args = p.parse_args(argv)
    try:
        if args.pairs_dir:
            pairs = [pr for d in args.pairs_dir for pr in build_pairs.load_pairs(d)]
        else:
            pairs = [build_pairs.build_builtin(c) for c in CASES]
        if not pairs:
            raise ValueError("no calibration pairs found")
        leaking = [pr["id"] for pr in pairs if not (pr["good"]["leak_check"]["passed"] and pr["bad"]["leak_check"]["passed"])]
        if leaking:
            raise ValueError(f"calibration artefacts fail the leak check: {leaking}")
        cfg = pairwise.load_judge_config(args.config)
        judge = pairwise.Judge(
            cfg, args.model, load_schema(args.schema), args.schema, args.rubric.read_text(encoding="utf-8"), args.max_budget_usd
        )
        summary = calibrate(judge, pairs, args.out)
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"run_calibration: {exc}\n")
        return 2
    summary["min_agreement"] = args.min_agreement
    summary["passed"] = (
        summary["agreement_rate"] is not None
        and summary["agreement_rate"] >= args.min_agreement
        and summary["judge_errors"] == 0
        and not summary["budget_stopped"]
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
