"""Per-arm trial cost: author cost + nested verifier cost, reported separately and as a total.

Author cost is `usage.total_cost_usd` of each `run_replay` results record. Verifier cost is
`<snapshots>/<task>/<arm>/<trial>/verifier_usage.json` written by `snapshot.py` (arm A2's nested
`vs review --runner` runs sit outside the author's budget). Nothing is guessed:

* a trial with no author cost, a missing `verifier_usage.json`, or `cost_complete: false` is UNKNOWN for that
  part and is counted in `*_unknown_trials`;
* an arm's total is the sum of the known parts and is flagged `total_is_lower_bound` when any part is unknown.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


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
        "Total = author cost + nested verifier cost. A total marked `>=` is a lower bound: some cost is unknown "
        "(not reported, or no complete verifier record) and is never guessed.",
        "",
        "| Arm | Trials | Author | Author unknown | Verifier | Verifier runs | Verifier unknown | Total |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for a in rows:
        total = f"{'>= ' if a['total_is_lower_bound'] else ''}{a['total_usd']:.4f}"
        lines.append(
            f"| {a['arm']} | {a['trials']} | {a['author_usd']:.4f} | {a['author_unknown_trials']} | "
            f"{a['verifier_usd']:.4f} | {a['verifier_invocations']} | {a['verifier_unknown_trials']} | {total} |"
        )
    return "\n".join(lines)
