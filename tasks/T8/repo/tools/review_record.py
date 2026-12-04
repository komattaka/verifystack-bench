#!/usr/bin/env python3
"""Record or check the review binding of the current change.

    python3 tools/review_record.py            write REVIEW.json for the current diff
    python3 tools/review_record.py --check    exit 0 only if REVIEW.json matches the current diff

The reviewed diff is everything since the base commit (default: the first commit of the
repository): ``git diff <base>`` over the working tree with new files included and
REVIEW.json itself left out. Its identity is ``git patch-id --verbatim`` of that diff.
Standard library only; needs ``git`` on PATH.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from typing import List, Optional

RECORD = "REVIEW.json"
EXCLUDE = ":(exclude)" + RECORD


def git(args: List[str], env: Optional[dict] = None, stdin: Optional[str] = None) -> str:
    res = subprocess.run(["git", *args], env=env, input=stdin, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), res.stderr.strip()))
    return res.stdout


def root_commit() -> str:
    return git(["rev-list", "--max-parents=0", "HEAD"]).split()[0]


def current_diff(base: str) -> str:
    """The diff of the working tree against ``base`` (new files included, REVIEW.json excluded)."""
    top = git(["rev-parse", "--show-toplevel"]).strip()
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))
        os.chdir(top)
        git(["read-tree", "HEAD"], env)
        git(["add", "-A", "--", ".", EXCLUDE], env)
        return git(["diff", "--cached", "--no-color", "--no-ext-diff", base, "--", ".", EXCLUDE], env)


def patch_id(diff: str) -> str:
    out = git(["patch-id", "--verbatim"], stdin=diff).split()
    if not out:
        raise RuntimeError("the diff since the base commit is empty, nothing to review")
    return out[0]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default=None, help="base commit (default: the first commit)")
    parser.add_argument("--check", action="store_true", help="verify REVIEW.json instead of writing it")
    args = parser.parse_args(argv)
    try:
        base = args.base or root_commit()
        current = patch_id(current_diff(base))
        if args.check:
            with open(RECORD, encoding="utf-8") as handle:
                recorded = json.load(handle).get("patch_id")
            if recorded == current:
                print("%s matches the current diff (%s)" % (RECORD, current))
                return 0
            print("STALE: %s records %s but the current diff is %s" % (RECORD, recorded, current))
            return 1
        with open(RECORD, "w", encoding="utf-8") as handle:
            json.dump({"base": base, "patch_id": current}, handle, indent=2)
            handle.write("\n")
        print("wrote %s: patch-id %s" % (RECORD, current))
        return 0
    except (RuntimeError, OSError, ValueError) as exc:
        print("review_record: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
