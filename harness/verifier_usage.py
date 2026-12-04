"""Nested-verifier cost accounting (arm A2).

In arm A2 the author agent may run `vs review --runner`, which starts a nested `claude -p` verifier. Its spend is
outside the author's `--max-budget-usd` and absent from the trial's `usage` record. This module collects it
from two sources and never guesses:

* the bench tee log (`<git-common-dir>/bench-verifier.jsonl`, one JSON line per invocation, written by
  `harness/runner_tee.py`, which `setup_verifystack.py` puts in front of the runner argv). It survives
  repeated reviews of the same patch-id.
* `.verifystack/run/*/runner.stdout`. The kit keys a run directory by patch-id, so a second review of the
  same patch-id overwrites the first: this source can undercount. It is only a floor / cross-check.

Claude Code JSON results (`--output-format json`) carry `total_cost_usd`, `usage` and `num_turns`. A field
that is absent stays null. A summed field is null when no invocation reported it, and `cost_complete` is true only
when every counted invocation reported a cost and no source disagrees.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

TEE_LOG_NAME = "bench-verifier.jsonl"
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
SUM_FIELDS = ("total_cost_usd",) + TOKEN_FIELDS + ("num_turns",)


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def parse_claude_result(text: str) -> Dict[str, Optional[float]]:
    """Fields of the Claude Code JSON result object in `text`; all None when it is not one."""
    out: Dict[str, Optional[float]] = {k: None for k in SUM_FIELDS}
    try:
        obj = json.loads(text)
    except ValueError:
        return out
    events = obj if isinstance(obj, list) else [obj]  # a stream-json array: take the last result event
    results = [e for e in events if isinstance(e, dict) and e.get("type") == "result"]
    if not results:
        return out
    ev = results[-1]
    usage = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
    out["total_cost_usd"] = _num(ev.get("total_cost_usd"))
    out["num_turns"] = _num(ev.get("num_turns"))
    for key in TOKEN_FIELDS:
        out[key] = _num(usage.get(key))
    return out


def git_common_dir(repo: Path) -> Optional[Path]:
    res = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo), capture_output=True, text=True, check=False)
    if res.returncode != 0 or not res.stdout.strip():
        return None
    path = Path(res.stdout.strip())
    return path if path.is_absolute() else (repo / path).resolve()


def read_tee_log(repo: Path) -> Optional[List[str]]:
    """Raw stdout of every logged invocation; None when there is no log. An unreadable line counts as one
    invocation with unparseable output (it is never dropped)."""
    common = git_common_dir(repo)
    if common is None or not (common / TEE_LOG_NAME).is_file():
        return None
    outputs: List[str] = []
    for line in (common / TEE_LOG_NAME).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            outputs.append(rec["stdout"] if isinstance(rec.get("stdout"), str) else "")
        except (ValueError, KeyError, AttributeError):
            outputs.append("")
    return outputs


def read_run_dirs(repo: Path) -> List[str]:
    run = repo / ".verifystack" / "run"
    if not run.is_dir():
        return []
    return [p.read_text(encoding="utf-8", errors="replace") for p in sorted(run.glob("*/runner.stdout"))]


def summarize_outputs(outputs: List[str], source: str, run_dir_outputs: int) -> Dict[str, Any]:
    parsed = [parse_claude_result(o) for o in outputs]
    summary: Dict[str, Any] = {
        "source": source,
        "invocations": len(outputs),
        "invocations_with_cost": sum(1 for p in parsed if p["total_cost_usd"] is not None),
        "run_dir_outputs": run_dir_outputs,
    }
    for key in SUM_FIELDS:
        vals = [p[key] for p in parsed if p[key] is not None]
        total = sum(vals) if vals else None
        summary[key] = round(total, 8) if total is not None and key == "total_cost_usd" else total
    limitations: List[str] = []
    complete = summary["invocations_with_cost"] == summary["invocations"]
    if not complete:
        limitations.append("some invocations reported no total_cost_usd (timeout, error or unparseable output)")
    if source == "run_dir" and run_dir_outputs:
        complete = False
        limitations.append("no tee log: run directories are keyed by patch-id, repeated reviews of one patch-id overwrite each other, so the count is a floor")
    if source == "tee_log" and run_dir_outputs > len(outputs):
        complete = False
        limitations.append("more run directories than logged invocations: the tee log is incomplete")
    if source == "none" and run_dir_outputs == 0:
        complete = True  # nothing ran and nothing exists
    summary["cost_complete"] = complete
    summary["limitations"] = limitations
    return summary


def collect(repo: Path) -> Dict[str, Any]:
    """The `verifier_usage` summary for one trial repository."""
    repo = Path(repo)
    logged = read_tee_log(repo)
    run_outputs = read_run_dirs(repo)
    if logged is not None:
        return summarize_outputs(logged, "tee_log", len(run_outputs))
    if run_outputs:
        return summarize_outputs(run_outputs, "run_dir", len(run_outputs))
    return summarize_outputs([], "none", 0)
