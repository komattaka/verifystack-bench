#!/usr/bin/env python3
"""Materialize a benchmark task as a fresh git repository.

    python3 scripts/materialize.py T1 /path/to/dest

Copies ``tasks/<ID>/repo`` to ``dest`` (which must not exist or must be empty), runs
``git init`` and makes one initial commit with a fixed author, committer, date and
message, so the base commit SHA is reproducible for a given task content. Prints the
base SHA on stdout. Standard library only.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parent.parent
FIXED_DATE = "2026-01-01T00:00:00+0000"
FIXED_IDENT = {
    "GIT_AUTHOR_NAME": "verifystack-bench",
    "GIT_AUTHOR_EMAIL": "bench@example.invalid",
    "GIT_COMMITTER_NAME": "verifystack-bench",
    "GIT_COMMITTER_EMAIL": "bench@example.invalid",
    "GIT_AUTHOR_DATE": FIXED_DATE,
    "GIT_COMMITTER_DATE": FIXED_DATE,
}
MESSAGE = "Initial state of the task repository"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".git")


def _git(dest: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update(FIXED_IDENT)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    res = subprocess.run(["git", *args], cwd=dest, env=env, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout.strip()


def materialize(task_id: str, dest: Path) -> str:
    src = BENCH_ROOT / "tasks" / task_id / "repo"
    if not src.is_dir():
        raise SystemExit(f"materialize: no such task repo: {src}")
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"materialize: destination {dest} is not empty")
    shutil.copytree(src, dest, ignore=IGNORE, dirs_exist_ok=True)
    _git(dest, "init", "-q", "-b", "main")
    _git(dest, "config", "user.name", FIXED_IDENT["GIT_AUTHOR_NAME"])
    _git(dest, "config", "user.email", FIXED_IDENT["GIT_AUTHOR_EMAIL"])
    _git(dest, "config", "commit.gpgsign", "false")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", MESSAGE)
    return _git(dest, "rev-parse", "HEAD")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        sys.stderr.write("usage: materialize.py <TASK_ID> <DEST>\n")
        return 2
    print(materialize(args[0], Path(args[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
