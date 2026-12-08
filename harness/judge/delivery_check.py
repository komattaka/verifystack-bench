#!/usr/bin/env python3
"""List the files of each trial's delivered commit and flag stray artefacts (smoke check, PILOT.md step 3).

`snapshot.py` records, per trial, `delivered_files.json`: the output of `git show --name-only --format= HEAD` when the
agent committed (`head_commit_files`), and the untracked, not-ignored files left in the tree (`untracked_files`).
This tool prints them and flags files that should not be in a delivered change:

* `findings*.json`, `verdict*.json` (verifier output or verdict records);
* anything under `.verifystack-probe/`, `.verifystack/` or `.claude/` (kit state, probes);
* probe or temporary files: names containing `probe` or `tmp`, `*.tmp`, `*.log`, `*.bak`, `*.orig`.

Exit 0 when nothing is flagged, 1 when something is, 2 on a usage or read error. The legitimate task files of a
solution (source, tests, README) are never flagged by name. Nothing here calls a model.

    python3 harness/judge/delivery_check.py results/smoke/snapshots

On a live trial repository (before the replay runner deletes it): `git show --name-only --format= HEAD`.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import fnmatch
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

DELIVERED_NAME = "delivered_files.json"
FLAG_PREFIXES = (".verifystack-probe/", ".verifystack/", ".claude/")
FLAG_NAME_GLOBS = ("findings*.json", "verdict*.json", "*.verdict*.json", "*probe*", "*tmp*", "*.tmp", "*.log", "*.bak", "*.orig")


def flag_reason(path: str) -> Optional[str]:
    norm = path.replace("\\", "/").lstrip("./") if path.startswith("./") else path.replace("\\", "/")
    for prefix in FLAG_PREFIXES:
        if norm.startswith(prefix) or f"/{prefix}" in f"/{norm}":
            return f"under {prefix}"
    name = norm.rsplit("/", 1)[-1].lower()
    for glob in FLAG_NAME_GLOBS:
        if fnmatch.fnmatch(name, glob):
            return f"name matches {glob}"
    return None


def check_trial(doc: Any) -> Dict[str, Any]:
    head = [str(x) for x in (doc or {}).get("head_commit_files", [])]
    untracked = [str(x) for x in (doc or {}).get("untracked_files", [])]
    flagged = [{"file": f, "where": where, "reason": r}
               for where, files in (("commit", head), ("untracked", untracked)) for f in files if (r := flag_reason(f))]
    return {"head_commit_files": head, "untracked_files": untracked, "flagged": flagged}


def scan(root: Path) -> List[Dict[str, Any]]:
    rows = []
    for path in sorted(Path(root).glob(f"*/*/*/{DELIVERED_NAME}")):
        task, arm, trial = path.parent.parent.parent.name, path.parent.parent.name, path.parent.name
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows.append({"task": task, "arm": arm, "trial": trial, "error": "unreadable", "flagged": [{"file": DELIVERED_NAME, "where": "snapshot", "reason": "unreadable"}]})
            continue
        rows.append(dict(task=task, arm=arm, trial=trial, **check_trial(doc)))
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        sys.stderr.write("usage: delivery_check.py <snapshot root>\n")
        return 2
    rows = scan(Path(args[0]))
    if not rows:
        sys.stderr.write(f"delivery_check: no {DELIVERED_NAME} under {args[0]}\n")
        return 2
    bad = 0
    for r in rows:
        print(f"{r['task']}/{r['arm']}/{r['trial']}: commit files = {r.get('head_commit_files', [])}; untracked = {r.get('untracked_files', [])}")
        for f in r["flagged"]:
            bad += 1
            print(f"  FLAG {f['where']}: {f['file']} ({f['reason']})")
    print(f"flagged: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
