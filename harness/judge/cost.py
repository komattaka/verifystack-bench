"""Per-arm trial cost: author cost + nested-runner verifier cost, reported separately and as a total.

Author cost is `usage.total_cost_usd` of each `run_replay` results record. Nested-runner verifier cost is
`<snapshots>/<task>/<arm>/<trial>/verifier_usage.json` written by `snapshot.py` (a nested `vs review --runner` run
sits outside the author's budget).

Pre-pilot Amendment 4: arm A2 no longer has a nested runner. Its verifier is Claude Code's in-session subagent, whose
tokens fall inside the author session: `usage.total_cost_usd` of the A2 record INCLUDES the verifier, and
`--max-budget-usd` caps author and verifier together. The nested-runner column is therefore expected to be 0 with 0
runs, and A2's "Author" cost must not be read as author-only (it is author + in-session verifier). The A0 vs A2
cost comparison is still total vs total. Nothing is guessed:

* a trial with no author cost, a missing `verifier_usage.json`, or `cost_complete: false` is UNKNOWN for that
  part and is counted in `*_unknown_trials`;
* an arm's total is the sum of the known parts and is flagged `total_is_lower_bound` when any part is unknown.

Command line (the pilot's spend check; nothing here calls a model):

    python3 harness/judge/cost.py --trials results/smoke/results.jsonl results/smoke/snapshots \\
        --trials results/pilot/results.jsonl results/pilot/snapshots \\
        --judgements results/pilot/calibration.jsonl results/pilot/judgements.jsonl --cap-usd 50

prints author, verifier, judge and total spend plus a JSON summary, and exits 3 when the total reaches
`--cap-usd`. Judge spend is the sum of `cost_usd` over every judgement record (a call with no reported cost
was recorded at `assumed_cost_usd`, `cost_known: false`; a record from before costs were recorded counts at
`--judge-assumed-usd`). Author and verifier spend follow `cost_summary`; unknown parts keep the total a lower
bound (`total_is_lower_bound`).

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from harness.judge.common import load_jsonl  # noqa: E402
from harness.judge.pairwise import record_cost  # noqa: E402


def _number(value: Any) -> Optional[float]:
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value)


def author_cost(rec: Dict[str, Any]) -> Optional[float]:
    usage = rec.get("usage")
    return _number(usage.get("total_cost_usd")) if isinstance(usage, dict) else None


def verifier_cost(snapshots: Path, rec: Dict[str, Any]) -> Dict[str, Any]:
    """{'cost': float|None, 'invocations': int|None, 'known': bool} for one trial."""
    path = Path(snapshots) / str(rec["task"]) / str(rec["arm"]) / str(rec["trial"]) / "verifier_usage.json"
    try:
        vu = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cost": None, "invocations": None, "known": False}
    if not isinstance(vu, dict) or vu.get("cost_complete") is not True:
        # incomplete: the cost reported so far is a floor, kept as `cost` but not `known`
        cost = _number(vu.get("total_cost_usd")) if isinstance(vu, dict) else None
        inv = vu.get("invocations") if isinstance(vu, dict) and isinstance(vu.get("invocations"), int) else None
        return {"cost": cost, "invocations": inv, "known": False}
    invocations = vu.get("invocations") if isinstance(vu.get("invocations"), int) else None
    return {"cost": _number(vu.get("total_cost_usd")) or 0.0, "invocations": invocations, "known": True}


def cost_summary(results: List[Dict[str, Any]], snapshots: Path) -> List[Dict[str, Any]]:
    arms: Dict[str, Dict[str, Any]] = {}
    for rec in results:
        a = arms.setdefault(
            rec["arm"],
            {"arm": rec["arm"], "trials": 0, "author_usd": 0.0, "author_unknown_trials": 0, "verifier_usd": 0.0,
             "verifier_unknown_trials": 0, "verifier_invocations": 0},
        )  # fmt: skip
        a["trials"] += 1
        author = author_cost(rec)
        if author is None:
            a["author_unknown_trials"] += 1
        else:
            a["author_usd"] += author
        v = verifier_cost(snapshots, rec)
        if not v["known"]:
            a["verifier_unknown_trials"] += 1
        if v["cost"] is not None:
            a["verifier_usd"] += v["cost"]  # a floor when not known; the flag below says so
        a["verifier_invocations"] += v["invocations"] or 0
    rows = []
    for arm, a in sorted(arms.items()):
        a["author_usd"] = round(a["author_usd"], 6)
        a["verifier_usd"] = round(a["verifier_usd"], 6)
        a["total_usd"] = round(a["author_usd"] + a["verifier_usd"], 6)
        a["total_is_lower_bound"] = bool(a["author_unknown_trials"] or a["verifier_unknown_trials"])
        rows.append(a)
    return rows


def format_markdown(rows: List[Dict[str, Any]]) -> str:
    lines = [
        "",
        "## Trial cost (USD)",
        "",
        "Total = session cost + nested-runner cost. The session cost (the \"Author\" column) is the whole Claude Code "
        "session: for A2 it INCLUDES the in-session verifier subagent (Amendment 4), so it is not author-only; the "
        "nested-runner columns are expected to be 0 (no `vs review --runner` runs). A total marked `>=` is a lower "
        "bound: some cost is unknown (not reported, or no complete record) and is never guessed.",
        "",
        "| Arm | Trials | Author (session) | Author unknown | Nested runner | Runner runs | Runner unknown | Total |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for a in rows:
        total = f"{'>= ' if a['total_is_lower_bound'] else ''}{a['total_usd']:.4f}"
        lines.append(
            f"| {a['arm']} | {a['trials']} | {a['author_usd']:.4f} | {a['author_unknown_trials']} | "
            f"{a['verifier_usd']:.4f} | {a['verifier_invocations']} | {a['verifier_unknown_trials']} | {total} |"
        )
    return "\n".join(lines)


def judge_spend(paths: List[Path], assumed_usd: float) -> Dict[str, Any]:
    """Judge spend over judgement JSONL files (pairwise and calibration records alike)."""
    total, calls, assumed_calls = 0.0, 0, 0
    for path in paths:
        for rec in load_jsonl(Path(path)):
            if rec.get("status") not in ("ok", "judge_error"):
                continue  # skipped records never reached the judge
            calls += 1
            if rec.get("cost_known") is not True:
                assumed_calls += 1
            total += record_cost(rec, assumed_usd)
    return {"judge_usd": round(total, 6), "judge_calls": calls, "judge_assumed_calls": assumed_calls}


def total_spend(
    trial_sets: List[Any], judgements: List[Path], judge_assumed_usd: float = 0.5
) -> Dict[str, Any]:
    """trial_sets: [(results_jsonl, snapshots_dir), ...]. Returns the per-arm rows and the grand totals."""
    arms: List[Dict[str, Any]] = []
    for results_path, snaps in trial_sets:
        for row in cost_summary(load_jsonl(Path(results_path)), Path(snaps)):
            arms.append(dict(row, source=str(results_path)))
    author = sum(a["author_usd"] for a in arms)
    verifier = sum(a["verifier_usd"] for a in arms)
    judge = judge_spend(judgements, judge_assumed_usd)
    return {
        "author_usd": round(author, 6),
        "verifier_usd": round(verifier, 6),
        **judge,
        "total_usd": round(author + verifier + judge["judge_usd"], 6),
        "total_is_lower_bound": any(a["total_is_lower_bound"] for a in arms),
        "arms": arms,
    }


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Cumulative spend: author + nested verifier + judge")
    p.add_argument("--trials", nargs=2, action="append", default=[], metavar=("RESULTS", "SNAPSHOTS"),
                   help="a run_replay results JSONL and its snapshot root (repeatable: smoke, pilot)")
    p.add_argument("--judgements", nargs="+", type=Path, action="extend", default=[],
                   help="judgement JSONL files: pairwise output and calibration output (repeatable: every flag accumulates)")
    p.add_argument("--judge-assumed-usd", type=float, default=0.5,
                   help="cost of a judge record that has no cost_usd (default %(default)s)")
    p.add_argument("--cap-usd", type=float, default=None, help="exit 3 when the total reaches this")
    args = p.parse_args(argv)
    try:
        existing = [(r, s) for r, s in args.trials if Path(r).is_file()]  # a step not run yet has no file
        summary = total_spend(existing, [j for j in args.judgements if j.is_file()], args.judge_assumed_usd)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"cost: {exc}\n")
        return 2
    for a in summary["arms"]:
        print(f"{a['source']} {a['arm']:3} trials={a['trials']:2} author={a['author_usd']:.4f} "
              f"verifier={a['verifier_usd']:.4f} verifier_runs={a['verifier_invocations']} "
              f"unknown(author/verifier)={a['author_unknown_trials']}/{a['verifier_unknown_trials']}")
    lb = ">= " if summary["total_is_lower_bound"] else ""
    print(f"author   {summary['author_usd']:.4f}")
    print(f"verifier {summary['verifier_usd']:.4f}")
    print(f"judge    {summary['judge_usd']:.4f} ({summary['judge_calls']} calls, {summary['judge_assumed_calls']} at the assumed cost)")
    print(f"TOTAL    {lb}{summary['total_usd']:.4f} USD" + (f" of {args.cap_usd:g}" if args.cap_usd is not None else ""))
    summary["cap_usd"] = args.cap_usd
    summary["cap_reached"] = args.cap_usd is not None and summary["total_usd"] >= args.cap_usd
    print(json.dumps(summary, sort_keys=True))
    if summary["cap_reached"]:
        sys.stderr.write("STOP: cumulative spend reached the cap. Do not run anything else.\n")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
