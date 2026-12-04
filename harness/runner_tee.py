#!/usr/bin/env python3
"""Pass-through wrapper placed in front of the verifier runner argv (arm A2).

    runner_tee.py -- claude -p ...

The kit's `vs review --runner` writes `.verifystack/run/<patch-id>/runner.stdout`, which a second review of
the same patch-id overwrites. This wrapper runs the real command with the same stdin, hands its stdout, stderr
and exit code back unchanged, and appends one JSON line per invocation to `<git-common-dir>/bench-verifier.jsonl`
(the git directory of the trial repository, outside the tree; the runner's disposable worktree shares it).
`harness/judge/snapshot.py` reads that log before the trial repo is deleted. A logging failure never changes the
runner's result. Known limit: on a runner timeout the kit kills only this wrapper (SIGKILL), so the log line for
that invocation is missing and the cost is counted as unknown through the run-directory cross-check.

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
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.verifier_usage import TEE_LOG_NAME, git_common_dir  # noqa: E402


def _log(stdout: bytes, exit_code: Optional[int]) -> None:
    try:
        common = git_common_dir(Path.cwd())
        if common is None:
            raise OSError("no git directory")
        rec = {"exit": exit_code, "stdout": stdout.decode("utf-8", errors="replace")}
        with (common / TEE_LOG_NAME).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"runner_tee: not logged ({exc})\n")


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--" not in args or args.index("--") == len(args) - 1:
        sys.stderr.write("usage: runner_tee.py -- <command...>\n")
        return 2
    command = args[args.index("--") + 1:]
    data = None if sys.stdin is None or sys.stdin.isatty() else sys.stdin.buffer.read()
    try:
        proc = subprocess.run(command, input=data, stdin=None if data is not None else subprocess.DEVNULL,
                              capture_output=True, check=False, env=dict(os.environ))
    except OSError as exc:
        sys.stderr.write(f"runner_tee: cannot start {command[0]!r}: {exc}\n")
        _log(b"", 127)
        return 127
    _log(proc.stdout, proc.returncode)
    sys.stdout.buffer.write(proc.stdout)
    sys.stdout.buffer.flush()
    sys.stderr.buffer.write(proc.stderr)
    sys.stderr.buffer.flush()
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
