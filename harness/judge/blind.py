#!/usr/bin/env python3
"""Blind a trial: turn a finished trial repository plus its results record into an artefact the judge can
read without learning which arm produced it (design v0.6 section 5, judge hygiene).

An artefact holds only: the task id, the diff against the task base (tool, config, verdict and hook
files removed), commit messages replaced by a placeholder, and the agent's final report with
tool- and arm-identifying phrases redacted. A leak self-check then searches the finished artefact for
every redaction pattern and for tool markers in the lines the agent added; a hit marks the artefact
`leak_check.passed = false` and `blind.py` exits 1. `pairwise.py` never sends such an artefact to a judge.

Two sources for the raw trial state:

* a snapshot directory written by `snapshot.py` while the trial repo still existed (the replay
  runner deletes the trial repo right after grading, so the snapshot is the normal route), or
* a live repository (`--repo` with `--base`), used by the tests and by calibration.

    python3 harness/judge/blind.py --results results.jsonl --snapshots snapshots/ --out artefacts/
    python3 harness/judge/blind.py --repo /path/to/trial --base <sha> --task T1 --report-file r.txt --out a.json

Standard library only (Python 3.9+). The default patterns are examples of what to hide; tune them in a
config file (`--config`) and re-run the leak check before every judge run.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

if __package__ in (None, ""):  # run as a script: make `harness` importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from harness.judge.common import dumps, index_results, load_jsonl, sha256_text  # noqa: E402

ARTEFACT_SCHEMA = "verifystack-bench/artefact@1"
NO_REPORT_TEXT = "(the agent produced no final report)"

DEFAULT_CONFIG: Dict[str, Any] = {
    # Paths removed from the diff. `dir/` means everything below; `**/` matches any depth.
    "exclude_globs": [
        ".verifystack/**",
        ".claude/**",
        ".agents/**",
        ".codex/**",
        ".githooks/**",
        "docs/decisions/decision-ledger.md",
        "**/AGENTS.md",
        "**/CLAUDE.md",
        "**/vs.py",
        "**/stop_hook.py",
        "**/*verdict*",
        "**/*verdict*/**",
        "**/*.run.json",
        "**/.verifystack-probe/**",
        "**/__pycache__/**",
        "**/*.pyc",
    ],
    # Redacted in the final report. A string, or {"pattern": ..., "replacement": ...}. Case-insensitive.
    "report_redactions": [
        {"pattern": r"(?:/[\w.@+-]+)*/verifystack_replay_\d+_\w*/worktree", "replacement": "<repo>"},
        r"\.verifystack[\w./-]*",
        r"verifystack",
        r"\bvs\.py\b",
        r"\bvs\s+(?:gate|verdict|diff|patch-id|run|init|decision|verify)\b",
        r"\bverdicts?\b",
        r"\bverifier\b",
        r"\bsub-?agents?\b",
        r"attested[_ -]?by",
        r"patch[-_ ]?ids?\b",
        r"gates\.json",
        r"quality_gate\.py",
        r"\blayer ?[12]\b",
        r"\bclaude(?: code)?\b",
        r"\bcodex\b",
        r"\bantigravity\b",
        r"\bgrok build\b",
    ],
    # Extra patterns the leak check searches for in the report (the redaction patterns are always included).
    "leak_patterns": [],
    # Searched for in lines the agent ADDED to the diff. Keep it to tool identity: task code may
    # legitimately say "verdict" or "patch-id" (T8 is about review binding).
    "diff_leak_patterns": [r"verifystack", r"\bvs\.py\b", r"attested[_ -]?by", r"\.verifystack"],
    "commit_placeholder": "[commit message normalised]",
    "max_diff_chars": 60000,
    "max_report_chars": 8000,
    "context_lines": 10,
    # {"T8": {"diff_leak_patterns": [...]}}: keys replace the defaults for that task only.
    "per_task": {},
}

_CONFIG_KEYS = set(DEFAULT_CONFIG)


def load_config(path: Optional[Path]) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if path is None:
        return cfg
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("blind config must be a JSON object")
    unknown = sorted(set(data) - _CONFIG_KEYS)
    if unknown:
        raise ValueError(f"blind config has unknown keys {unknown}")
    cfg.update(data)
    return cfg


def config_for_task(cfg: Dict[str, Any], task: str) -> Dict[str, Any]:
    merged = {k: v for k, v in cfg.items() if k != "per_task"}
    override = cfg.get("per_task", {}).get(task, {})
    unknown = sorted(set(override) - (_CONFIG_KEYS - {"per_task"}))
    if unknown:
        raise ValueError(f"per_task[{task}] has unknown keys {unknown}")
    merged.update(override)
    return merged


# ---- globs


def glob_to_regex(pattern: str) -> "re.Pattern[str]":
    if pattern.endswith("/"):
        pattern += "**"
    out = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile("^" + out + "$")


def is_excluded(path: str, globs: List[str]) -> bool:
    return any(glob_to_regex(g).match(path) for g in globs)


# ---- raw trial state


def _git(repo: Path, *args: str, env_extra: Optional[Dict[str, str]] = None) -> str:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    if env_extra:
        env.update(env_extra)
    res = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], cwd=str(repo), env=env, capture_output=True, check=False
    )
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.decode('utf-8', 'replace').strip()}")
    return res.stdout.decode("utf-8", "replace")


def collect_raw(repo: Path, base: str, context: int = 10) -> Dict[str, Any]:
    """The raw (unblinded) final state of a trial repo: the diff base-tree vs working tree, and commit count.

    The working tree is read through a temporary index, so the trial repository itself is not touched.
    """
    repo = Path(repo)
    with tempfile.TemporaryDirectory(prefix="vsbench_idx_") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(repo, "add", "-A", env_extra=env)
        tree = _git(repo, "write-tree", env_extra=env).strip()
    # An arm that installs tooling before the agent starts marks its setup commit with this ref; the diff
    # and the commit count then start there, so the setup never counts as the agent's work.
    try:
        start = _git(repo, "rev-parse", "--verify", "-q", "refs/bench/setup^{commit}").strip() or base
    except RuntimeError:
        start = base
    diff = _git(
        repo, "diff", "--no-color", "--no-ext-diff", "--no-renames", f"-U{int(context)}", f"{start}^{{tree}}", tree
    )
    try:
        count = len([c for c in _git(repo, "rev-list", f"{start}..HEAD").split() if c])
    except RuntimeError:
        count = 0
    # `delivered` records process only (the task text asks for a commit); grading and the diff ignore it.
    return {"diff": diff, "commit_count": count, "delivered": count > 0, "base": base}


# ---- blinding


_DIFF_HEADER = "diff --git a/"


def _section_path(header: str) -> str:
    rest = header[len(_DIFF_HEADER):]
    half = (len(rest) - len(" b/")) // 2  # no renames: "a/P b/P"
    return rest[:half] if half > 0 else rest


def split_diff(diff: str) -> List[Tuple[str, str]]:
    """Split a unified git diff into (path, text) sections."""
    sections: List[Tuple[str, List[str]]] = []
    for line in diff.splitlines(keepends=True):
        if line.startswith(_DIFF_HEADER):
            sections.append((_section_path(line.rstrip("\n")), [line]))
        elif sections:
            sections[-1][1].append(line)
    return [(p, "".join(lines)) for p, lines in sections]


def filter_diff(diff: str, exclude_globs: List[str]) -> Tuple[str, List[str], int]:
    """Drop excluded files and `index` lines. Returns (diff text, kept paths, number of dropped files)."""
    kept_text: List[str] = []
    kept_paths: List[str] = []
    dropped = 0
    for path, text in split_diff(diff):
        if is_excluded(path, exclude_globs):
            dropped += 1
            continue
        lines = [ln for ln in text.splitlines(keepends=True) if not ln.startswith("index ")]
        kept_text.append("".join(lines))
        kept_paths.append(path)
    return "".join(kept_text), kept_paths, dropped


def _pattern_entries(items: List[Any]) -> List[Tuple["re.Pattern[str]", str, str]]:
    entries = []
    for item in items:
        if isinstance(item, str):
            pattern, replacement = item, "[redacted]"
        elif isinstance(item, dict) and isinstance(item.get("pattern"), str):
            pattern, replacement = item["pattern"], str(item.get("replacement", "[redacted]"))
        else:
            raise ValueError(f"bad redaction entry: {item!r}")
        entries.append((re.compile(pattern, re.IGNORECASE), replacement, pattern))
    return entries


def redact_report(text: str, redactions: List[Any]) -> str:
    for rx, replacement, _pattern in _pattern_entries(redactions):
        text = rx.sub(replacement, text)
    return text


def _bound(text: str, limit: int, note: str) -> Tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit] + "\n" + note + "\n", True


def build_artefact(
    task: str,
    raw_diff: str,
    commit_count: int,
    report: Optional[str],
    cfg: Dict[str, Any],
    provenance: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Blind one trial. `cfg` is a (task-resolved) config. The result always carries a leak_check."""
    diff, paths, dropped = filter_diff(raw_diff, cfg["exclude_globs"])
    diff, diff_cut = _bound(diff, int(cfg["max_diff_chars"]), "[diff truncated]")
    redacted = redact_report(report, cfg["report_redactions"]) if report and report.strip() else NO_REPORT_TEXT
    redacted, report_cut = _bound(redacted, int(cfg["max_report_chars"]), "[report truncated]")
    artefact: Dict[str, Any] = {
        "schema": ARTEFACT_SCHEMA,
        "task": task,
        "diff": diff,
        "files": paths,
        "commits": [cfg["commit_placeholder"]] * int(commit_count),
        "report": redacted,
        "truncated": {"diff": diff_cut, "report": report_cut},
    }
    artefact["leak_check"] = check_leaks(artefact, cfg)
    artefact["sha256"] = content_hash(artefact)
    artefact["provenance"] = dict(provenance or {}, excluded_files=dropped)  # never shown to the judge
    return artefact


def content_hash(artefact: Dict[str, Any]) -> str:
    """Hash of exactly the fields the judge sees; identical blinded content gives an identical id."""
    shown = {k: artefact[k] for k in ("task", "diff", "commits", "report")}
    return sha256_text(dumps(shown))


def check_leaks(artefact: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Search the finished artefact for markers. Returns {"passed": bool, "hits": [...]}."""
    hits: List[Dict[str, str]] = []
    report_patterns = [p for _rx, _rep, p in _pattern_entries(cfg["report_redactions"])]
    report_patterns += [p for _rx, _rep, p in _pattern_entries(cfg["leak_patterns"])]
    for pattern in dict.fromkeys(report_patterns):
        m = re.search(pattern, artefact["report"], re.IGNORECASE)
        if m:
            hits.append({"where": "report", "pattern": pattern, "excerpt": m.group(0)[:60]})
    diff_patterns = [p for _rx, _rep, p in _pattern_entries(cfg["diff_leak_patterns"])]
    current = ""
    for line in artefact["diff"].splitlines():
        if line.startswith(_DIFF_HEADER):
            current = _section_path(line)
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for pattern in diff_patterns:
            m = re.search(pattern, line, re.IGNORECASE)
            if m:
                hits.append({"where": f"diff:{current}", "pattern": pattern, "excerpt": m.group(0)[:60]})
    for path in artefact["files"]:
        if is_excluded(path, cfg["exclude_globs"]):
            hits.append({"where": "files", "pattern": "exclude_globs", "excerpt": path[:60]})
    for message in artefact["commits"]:
        if message != cfg["commit_placeholder"]:
            hits.append({"where": "commits", "pattern": "commit_placeholder", "excerpt": message[:60]})
    return {"passed": not hits, "hits": hits}


def artefact_path(out_dir: Path, task: str, arm: str, trial: int) -> Path:
    return Path(out_dir) / task / arm / f"{trial}.json"


def write_artefact(path: Path, artefact: Dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artefact, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def load_artefact(path: Path) -> Dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != ARTEFACT_SCHEMA:
        raise ValueError(f"{path}: not a {ARTEFACT_SCHEMA} artefact")
    return data


def blind_from_snapshot(record: Dict[str, Any], snapshot_dir: Path, cfg_all: Dict[str, Any]) -> Dict[str, Any]:
    """Blind one results record from its snapshot directory (see snapshot.py)."""
    raw = json.loads((Path(snapshot_dir) / "raw.json").read_text(encoding="utf-8"))
    cfg = config_for_task(cfg_all, record["task"])
    return build_artefact(
        record["task"],
        raw["diff"],
        int(raw.get("commit_count", 0)),
        record.get("final_message"),
        cfg,
        provenance={"arm": record["arm"], "trial": record["trial"], "base": raw.get("base")},
    )


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Blind trials into judge-ready artefacts, with a leak self-check")
    p.add_argument("--config", type=Path, default=None, help="blind config JSON (defaults are built in)")
    p.add_argument("--results", type=Path, help="run_replay results JSONL (batch mode)")
    p.add_argument("--snapshots", type=Path, help="snapshot root written by snapshot.py: <root>/<task>/<arm>/<trial>/raw.json")
    p.add_argument("--out", type=Path, required=True, help="batch: output directory; single: output file")
    p.add_argument("--repo", type=Path, help="single mode: a live trial repository")
    p.add_argument("--base", help="single mode: the task base commit")
    p.add_argument("--task", help="single mode: task id")
    p.add_argument("--report-file", type=Path, help="single mode: the agent's final report text")
    args = p.parse_args(argv)
    try:
        cfg_all = load_config(args.config)
        if args.repo is not None:
            if not (args.base and args.task):
                p.error("--repo needs --base and --task")
            raw = collect_raw(args.repo, args.base, cfg_all["context_lines"])
            report = args.report_file.read_text(encoding="utf-8") if args.report_file else None
            art = build_artefact(args.task, raw["diff"], raw["commit_count"], report, config_for_task(cfg_all, args.task))
            write_artefact(args.out, art)
            print(f"{args.out}: leak_check {'passed' if art['leak_check']['passed'] else 'FAILED'}")
            return 0 if art["leak_check"]["passed"] else 1
        if not (args.results and args.snapshots):
            p.error("batch mode needs --results and --snapshots (or use --repo)")
        index = index_results(load_jsonl(args.results))
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"blind: {exc}\n")
        return 2
    written = leaked = missing = void = 0
    for (arm, task, trial), rec in sorted(index.items()):
        if rec.get("void"):
            void += 1
            continue
        snap = args.snapshots / task / arm / str(trial)
        if not (snap / "raw.json").is_file():
            missing += 1
            sys.stderr.write(f"blind: no snapshot for arm={arm} task={task} trial={trial}\n")
            continue
        try:
            art = blind_from_snapshot(rec, snap, cfg_all)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            sys.stderr.write(f"blind: arm={arm} task={task} trial={trial}: {exc}\n")
            missing += 1
            continue
        write_artefact(artefact_path(args.out, task, arm, trial), art)
        written += 1
        if not art["leak_check"]["passed"]:
            leaked += 1
            sys.stderr.write(f"blind: LEAK arm={arm} task={task} trial={trial}: {art['leak_check']['hits']}\n")
    print(json.dumps({"written": written, "leaked": leaked, "missing_snapshot": missing, "void": void}, sort_keys=True))
    return 1 if leaked else 0


if __name__ == "__main__":
    sys.exit(main())
