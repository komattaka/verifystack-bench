#!/usr/bin/env python3
"""Verify-command wrapper that saves the raw final state of a trial repo, then runs the real grader.

`run_replay.py` deletes the trial repository right after grading, so the judge would have nothing to
read. Use this script as the `--verify-cmd`:

    --verify-cmd 'python3 /path/to/harness/judge/snapshot.py -- python3 grade.py'

It runs with the grader's working directory and environment, so it sees `VERIFYSTACK_TRIAL_WORKTREE`,
`VERIFYSTACK_COMMIT` (the task base), `VERIFYSTACK_TRIAL`, `VERIFYSTACK_TASK_ID` and `VERIFYSTACK_ARM`
(the arm name, set by the runner), plus `BENCH_SNAPSHOT_DIR` (absolute output root, exported in the
host shell). The arm is read from `VERIFYSTACK_ARM`, falling back to `BENCH_ARM` (the older pilot arms
file variable, which the runner no longer passes to the grader). With neither set the snapshot is not
saved and the reason is reported on stderr.

It writes `<BENCH_SNAPSHOT_DIR>/<task>/<arm>/<trial>/raw.json` (unblinded diff and commit count; it can
name the arm, so keep it out of anything the judge or an author can read) and, next to it,
`verifier_usage.json`: the cost of nested `vs review --runner` verifier runs (count, summed cost and tokens, null
where not reported, `cost_complete`; see `harness/verifier_usage.py`). It then executes the rest of the
command line and passes its exit code, stdout and stderr through unchanged. A snapshot failure never
changes the grading result: it is reported on stderr and `blind.py` later skips that trial as
`missing_snapshot`. This wrapper prints nothing on stdout.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from harness.judge.blind import collect_raw  # noqa: E402
from harness import verifier_usage  # noqa: E402

_SAFE = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")


def _component(value: str, what: str) -> str:
    if not value or value in (".", "..") or not set(value) <= _SAFE:
        raise ValueError(f"unsafe {what} for a snapshot path: {value!r}")
    return value


def write_snapshot(env: "os._Environ[str]") -> Path:
    root = Path(env["BENCH_SNAPSHOT_DIR"])
    if not root.is_absolute():
        raise ValueError("BENCH_SNAPSHOT_DIR must be an absolute path")
    task = _component(env["VERIFYSTACK_TASK_ID"], "task id")
    arm_raw = env.get("VERIFYSTACK_ARM") or env.get("BENCH_ARM")
    if not arm_raw:
        raise ValueError("arm name unknown: set VERIFYSTACK_ARM (or BENCH_ARM)")
    arm = _component(arm_raw, "arm name")
    trial = _component(env["VERIFYSTACK_TRIAL"], "trial")
    base = env["VERIFYSTACK_COMMIT"]
    if not base:
        raise ValueError("VERIFYSTACK_COMMIT is empty (the task base is unknown)")
    raw = collect_raw(Path(env["VERIFYSTACK_TRIAL_WORKTREE"]), base)
    dest = root / task / arm / trial
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "raw.json").write_text(json.dumps(raw, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    usage = verifier_usage.collect(Path(env["VERIFYSTACK_TRIAL_WORKTREE"]))
    (dest / "verifier_usage.json").write_text(json.dumps(usage, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return dest


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--" not in args or args.index("--") == len(args) - 1:
        sys.stderr.write("usage: snapshot.py -- <grader command...>\n")
        return 2
    command = args[args.index("--") + 1:]
    try:
        write_snapshot(os.environ)
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"snapshot: not saved ({type(exc).__name__}: {exc})\n")
    try:
        res = subprocess.run(command, check=False)
    except OSError as exc:
        sys.stderr.write(f"snapshot: cannot run the grader command: {exc}\n")
        return 127
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
