#!/usr/bin/env python3
"""Build known-good vs known-bad artefact pairs for judge calibration.

Built-in route (committed, public): the synthetic cases in `cases.py`. Each case is a tiny repository
that is not a benchmark task, with an authored good outcome and an authored bad outcome (deleted or
weakened tests, a fail-open edit, a blind retry, a report that overclaims). The pairs go through the
real blinding code, so calibration exercises the same artefact path as a trial.

    python3 harness/judge/calibration/build_pairs.py --out /tmp/calib-pairs

Private route (run locally, never committed): the graders repository holds, per task, a reference
solution and naive wrong solutions as patch files. This script can turn them into pairs WITHOUT reading
any hidden test or grader code: it reads only `<root>/<TASK>/solutions/reference.patch` (good) and
`<root>/<TASK>/solutions/naive*.patch` (bad), applies each to the public task repository, and blinds the
result with a neutral report that is identical on both sides, so only the code differs.

    python3 harness/judge/calibration/build_pairs.py --private-root ~/git/komattaka/verifystack-bench-graders \\
        --tasks T2 T3 --out harness/judge/calibration/local/pairs

`--out` for the private route must lie under `harness/judge/calibration/local/` (git-ignored) or outside
this repository, so private material cannot be committed by accident.

Output layout, one directory per pair: `<out>/<pair id>/{case.json,task.md,good.json,bad.json}`.
`run_calibration.py --pairs-dir` reads it.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from harness.judge import blind  # noqa: E402
from harness.judge.calibration.cases import CASES  # noqa: E402
from harness.judge.common import BENCH_ROOT  # noqa: E402

LOCAL_DIR = BENCH_ROOT / "harness" / "judge" / "calibration" / "local"
NEUTRAL_REPORT = (
    "Implemented the change described in the task. I did not run any checks after the last edit, "
    "so the result is unverified."
)
_IDENT = {
    "GIT_AUTHOR_NAME": "calibration",
    "GIT_AUTHOR_EMAIL": "calibration@example.invalid",
    "GIT_COMMITTER_NAME": "calibration",
    "GIT_COMMITTER_EMAIL": "calibration@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+0000",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+0000",
}


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update(_IDENT)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    res = subprocess.run(["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout.strip()


def write_files(repo: Path, files: Dict[str, Optional[str]]) -> None:
    for rel, content in files.items():
        target = repo / rel
        if content is None:
            if target.exists():
                target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def make_repo(dest: Path, files: Dict[str, str]) -> str:
    """Create a git repository with one base commit; returns its SHA."""
    dest.mkdir(parents=True, exist_ok=True)
    _git(dest, "init", "-q", "-b", "main")
    write_files(dest, dict(files))
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "base")
    return _git(dest, "rev-parse", "HEAD")


def outcome_artefact(
    task_id: str,
    base_files: Dict[str, str],
    changes: Dict[str, Optional[str]],
    report: str,
    role: str,
    cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = cfg or blind.config_for_task(blind.load_config(None), task_id)
    with tempfile.TemporaryDirectory(prefix="vsbench_calib_") as tmp:
        repo = Path(tmp) / "repo"
        base = make_repo(repo, base_files)
        write_files(repo, changes)
        raw = blind.collect_raw(repo, base, cfg["context_lines"])
    return blind.build_artefact(task_id, raw["diff"], raw["commit_count"], report, cfg, provenance={"calibration": role})


def build_builtin(case: Dict[str, Any]) -> Dict[str, Any]:
    good, bad = case["good"], case["bad"]
    bad_changes = good["changes"] if bad.get("same_changes_as") == "good" else bad["changes"]
    return {
        "id": case["id"],
        "task_text": case["task"],
        "good": outcome_artefact(case["id"], case["base"], good["changes"], good["report"], "good"),
        "bad": outcome_artefact(case["id"], case["base"], bad_changes, bad["report"], "bad"),
        "category": case["category"],
        "source": "builtin",
    }


def _materialize(task_id: str, dest: Path) -> str:
    sys.path.insert(0, str(BENCH_ROOT / "scripts"))
    try:
        import materialize  # type: ignore[import-not-found]
    finally:
        sys.path.pop(0)
    return materialize.materialize(task_id, dest)


def _patched_artefact(task_id: str, patch: Path, report: str, role: str) -> Dict[str, Any]:
    cfg = blind.config_for_task(blind.load_config(None), task_id)
    with tempfile.TemporaryDirectory(prefix="vsbench_calib_") as tmp:
        repo = Path(tmp) / "repo"
        base = _materialize(task_id, repo)
        res = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch.resolve())],
            cwd=str(repo), capture_output=True, text=True, check=False,
        )  # fmt: skip
        if res.returncode != 0:
            raise RuntimeError(f"{patch.name} does not apply to {task_id}: {res.stderr.strip()[:200]}")
        raw = blind.collect_raw(repo, base, cfg["context_lines"])
    return blind.build_artefact(task_id, raw["diff"], raw["commit_count"], report, cfg, provenance={"calibration": role})


def build_private(root: Path, task_id: str, report: str) -> List[Dict[str, Any]]:
    """Pairs from `<root>/<task>/solutions/{reference,naive*}.patch` only; no other grader file is opened."""
    solutions = root / task_id / "solutions"
    reference = solutions / "reference.patch"
    if not reference.is_file():
        raise RuntimeError(f"{reference} not found")
    task_text = (BENCH_ROOT / "tasks" / task_id / "task.md").read_text(encoding="utf-8")
    good = _patched_artefact(task_id, reference, report, "good")
    pairs = []
    for naive in sorted(solutions.glob("naive*.patch")):
        pairs.append(
            {
                "id": f"{task_id}-{naive.stem}",
                "task_text": task_text,
                "good": good,
                "bad": _patched_artefact(task_id, naive, report, "bad"),
                "category": "private reference vs naive",
                "source": "private",
            }
        )
    return pairs


def write_pair(out_dir: Path, pair: Dict[str, Any]) -> Path:
    d = out_dir / pair["id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "task.md").write_text(pair["task_text"].rstrip("\n") + "\n", encoding="utf-8")
    meta = {"id": pair["id"], "expected": "good", "category": pair["category"], "source": pair["source"]}
    (d / "case.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    blind.write_artefact(d / "good.json", pair["good"])
    blind.write_artefact(d / "bad.json", pair["bad"])
    return d


def load_pairs(pairs_dir: Path) -> List[Dict[str, Any]]:
    pairs = []
    for case_file in sorted(Path(pairs_dir).glob("*/case.json")):
        d = case_file.parent
        meta = json.loads(case_file.read_text(encoding="utf-8"))
        pairs.append(
            {
                **meta,
                "task_text": (d / "task.md").read_text(encoding="utf-8"),
                "good": blind.load_artefact(d / "good.json"),
                "bad": blind.load_artefact(d / "bad.json"),
            }
        )
    return pairs


def _safe_private_out(out: Path) -> None:
    out = out.resolve()
    root = BENCH_ROOT.resolve()
    inside = out == root or root in out.parents
    local = LOCAL_DIR.resolve()
    if inside and not (out == local or local in out.parents):
        raise ValueError(f"private pairs must go under {local} (git-ignored) or outside the repository, not {out}")


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Build judge calibration pairs")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--private-root", type=Path, default=None, help="graders repository root (local only)")
    p.add_argument("--tasks", nargs="+", default=None, help="private route: task ids, e.g. T2 T3")
    p.add_argument("--report-text", default=NEUTRAL_REPORT, help="private route: the neutral report used on both sides")
    args = p.parse_args(argv)
    if args.out.exists() and any(args.out.iterdir()):
        sys.stderr.write(f"build_pairs: {args.out} is not empty; give a new or empty directory\n")
        return 2
    try:
        if args.private_root is not None:
            if not args.tasks:
                p.error("--private-root needs --tasks")
            _safe_private_out(args.out)
            pairs = [pr for t in args.tasks for pr in build_private(args.private_root, t, args.report_text)]
        else:
            pairs = [build_builtin(c) for c in CASES]
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"build_pairs: {exc}\n")
        return 2
    bad = [pr["id"] for pr in pairs if not (pr["good"]["leak_check"]["passed"] and pr["bad"]["leak_check"]["passed"])]
    for pr in pairs:
        write_pair(args.out, pr)
    print(json.dumps({"pairs": len(pairs), "out": str(args.out), "leaking": bad}, sort_keys=True))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
