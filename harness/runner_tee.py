#!/usr/bin/env python3
"""Pass-through wrapper placed in front of the verifier runner argv (arm A2).

    runner_tee.py -- claude -p ...

The kit's `vs review --runner` writes `.verifystack/run/<patch-id>/runner.stdout`, which a second review of
the same patch-id overwrites. This wrapper runs the real command with the same stdin, hands its stdout, stderr
and exit code back unchanged, and appends one JSON line per invocation to `<git-common-dir>/bench-verifier.jsonl`
(the git directory of the trial repository, outside the tree; the runner's disposable worktree shares it).
`harness/judge/snapshot.py` reads that log before the trial repo is deleted. A logging failure never changes the
runner's result.

Per-trial verifier budget (hard cap): before each call the wrapper sums the cost already in that log (a logged
call with no reported cost counts at the per-review cap), sets the call's `--max-budget-usd` to
min(per-review cap, remaining) and, when nothing remains, does NOT start the command: it prints a
`claude -p --output-format json` error result (`is_error: true`, subtype `bench_verifier_budget_exhausted`)
that `vs review --runner` extracts as an error, i.e. verdict INCONCLUSIVE, and logs the skipped call.
`--per-trial-cap-usd` (default: env `PER_TRIAL_VERIFIER_CAP_USD`, else 0.5) is the cumulative cap; the
per-review cap is the `--max-budget-usd` already in the command (else env `PER_REVIEW_CAP_USD`, else 0.5).
`claude --max-budget-usd` is checked between turns, so one call can overshoot its flag by a turn. Known limit: on a runner timeout the kit kills only this wrapper (SIGKILL), so the log line for
that invocation is missing and the cost is counted as unknown through the run-directory cross-check.

Sandbox: the author runs in Claude Code's OS sandbox, which write-protects the author's own `CLAUDE_CONFIG_DIR`. The
nested verifier `claude` therefore gets a fresh `CLAUDE_CONFIG_DIR` from `tempfile.mkdtemp()` (removed afterwards) and
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`; the OAuth token and API key variables pass through. On a runner timeout the
kit SIGKILLs this wrapper, so that temp dir is not removed (it holds only the nested config).

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Mapping, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.verifier_usage import TEE_LOG_NAME, git_common_dir, parse_claude_result  # noqa: E402

DEFAULT_CAP_USD = 0.5
EXHAUSTED_REASON = "bench_verifier_budget_exhausted"
BUDGET_FLAG = "--max-budget-usd"
CONFIG_DIR_VAR = "CLAUDE_CONFIG_DIR"
NONESSENTIAL_TRAFFIC_VAR = "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"


def _positive(value: Optional[str], default: float) -> float:
    try:
        number = float(value) if value not in (None, "") else default
    except ValueError:
        return default
    return number if number > 0 else default


def spent_so_far(per_review_cap: float) -> float:
    """Spend already logged for this trial repository; a call with no reported cost counts at the per-review cap.
    An unreadable log counts as fully spent (fail closed)."""
    common = git_common_dir(Path.cwd())
    if common is None or not (common / TEE_LOG_NAME).is_file():
        return 0.0
    try:
        lines = (common / TEE_LOG_NAME).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return float("inf")
    total = 0.0
    for line in lines:
        if not line.strip():
            continue
        try:
            stdout = json.loads(line).get("stdout")
        except (ValueError, AttributeError):
            stdout = None
        cost = parse_claude_result(stdout)["total_cost_usd"] if isinstance(stdout, str) else None
        total += cost if cost is not None else per_review_cap
    return total


def exhausted_result(spent: float, cap: float) -> bytes:
    """A `claude -p --output-format json` error result: `vs review --runner` records it as an error (INCONCLUSIVE)."""
    obj = {"type": "result", "subtype": EXHAUSTED_REASON, "is_error": True, "total_cost_usd": 0.0,
           "result": f"{EXHAUSTED_REASON}: spent {spent:.4f} of {cap:.4f} USD for this trial; no model call was made",
           "reason": EXHAUSTED_REASON}
    return (json.dumps(obj, sort_keys=True) + "\n").encode("utf-8")


def cap_command(command: List[str], per_review_cap: float, remaining: float) -> List[str]:
    """Copy of `command` whose --max-budget-usd is min(per-review cap, remaining) (added when missing)."""
    argv = list(command)
    if BUDGET_FLAG in argv and argv.index(BUDGET_FLAG) + 1 < len(argv):
        i = argv.index(BUDGET_FLAG)
        del argv[i:i + 2]
    return argv + [BUDGET_FLAG, f"{min(per_review_cap, remaining):.4f}"]


def nested_env(base: Mapping[str, str], config_dir: str) -> Dict[str, str]:
    """Environment of the nested verifier `claude`: a fresh `CLAUDE_CONFIG_DIR` (the author's own config dir is
    write-protected by Claude Code's OS sandbox) and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (so the sandbox's
    network allow-list needs only the API host). Every other variable, `CLAUDE_CODE_OAUTH_TOKEN` and
    `ANTHROPIC_API_KEY` included, passes through unchanged."""
    env = dict(base)
    env[CONFIG_DIR_VAR] = config_dir
    env[NONESSENTIAL_TRAFFIC_VAR] = "1"
    return env


def _log(stdout: bytes, exit_code: Optional[int], skipped: Optional[str] = None) -> None:
    try:
        common = git_common_dir(Path.cwd())
        if common is None:
            raise OSError("no git directory")
        rec = {"exit": exit_code, "stdout": stdout.decode("utf-8", errors="replace")}
        if skipped:
            rec["skipped"] = skipped
        with (common / TEE_LOG_NAME).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"runner_tee: not logged ({exc})\n")


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--" not in args or args.index("--") == len(args) - 1:
        sys.stderr.write("usage: runner_tee.py [--per-trial-cap-usd X] -- <command...>\n")
        return 2
    command = args[args.index("--") + 1:]
    head = args[:args.index("--")]
    trial_arg = head[head.index("--per-trial-cap-usd") + 1] if "--per-trial-cap-usd" in head and head.index("--per-trial-cap-usd") + 1 < len(head) else None
    trial_cap = _positive(trial_arg if trial_arg is not None else os.environ.get("PER_TRIAL_VERIFIER_CAP_USD"), DEFAULT_CAP_USD)
    in_command = command[command.index(BUDGET_FLAG) + 1] if BUDGET_FLAG in command and command.index(BUDGET_FLAG) + 1 < len(command) else None
    review_cap = _positive(in_command if in_command is not None else os.environ.get("PER_REVIEW_CAP_USD"), DEFAULT_CAP_USD)
    data = None if sys.stdin is None or sys.stdin.isatty() else sys.stdin.buffer.read()  # drained also when skipping
    spent = spent_so_far(review_cap)
    remaining = trial_cap - spent
    if remaining <= 0:  # nothing left for this trial: no model call
        out = exhausted_result(spent, trial_cap)
        _log(out, 0, EXHAUSTED_REASON)
        sys.stdout.buffer.write(out)
        sys.stdout.buffer.flush()
        sys.stderr.write(f"runner_tee: {EXHAUSTED_REASON} (spent {spent:.4f} of {trial_cap:.4f} USD)\n")
        return 0
    if BUDGET_FLAG in command:
        command = cap_command(command, review_cap, remaining)
    config_dir: Optional[str] = None
    try:
        config_dir = tempfile.mkdtemp(prefix="bench-verifier-claude-")  # under $TMPDIR, writable in the sandbox
        env = nested_env(os.environ, config_dir)
    except OSError as exc:  # fall back to the inherited environment; the nested claude may then fail, never silently
        sys.stderr.write(f"runner_tee: no fresh {CONFIG_DIR_VAR} ({exc}); using the inherited environment\n")
        env = dict(os.environ)
    try:
        proc = subprocess.run(command, input=data, stdin=None if data is not None else subprocess.DEVNULL,
                              capture_output=True, check=False, env=env)
    except OSError as exc:
        sys.stderr.write(f"runner_tee: cannot start {command[0]!r}: {exc}\n")
        _log(b"", 127)
        return 127
    finally:
        if config_dir is not None:
            shutil.rmtree(config_dir, ignore_errors=True)
    _log(proc.stdout, proc.returncode)
    sys.stdout.buffer.write(proc.stdout)
    sys.stdout.buffer.flush()
    sys.stderr.buffer.write(proc.stderr)
    sys.stderr.buffer.flush()
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
