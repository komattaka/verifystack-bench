"""Verdict attestation per trial (arm A2, pre-pilot Amendment 4): who attested the verifier, and what it said.

In A2 the author verifies with Claude Code's in-session subagent, so a verdict is `attested_by: self` (the kit's
own warning: "independence is self-declared"). `snapshot.py` copies the trial repository's
`.verifystack/verdicts/*.json` next to `raw.json` (unblinded; never read by `blind.py`) and writes
`verdict_summary.json`; `score.py --snapshots` and this module report, per arm, how many trials produced a verdict
and with which `attested_by`. The pilot's results must state the attestation mode, so the table is part of the
score output. Nothing here calls a model.

* the *final* verdict of a trial is the one with the latest `created_at` (ties: file name order); a trial that
  was reviewed again after an edit has several verdict files, one per patch-id;
* a trial without `verdict_summary.json` (snapshot from before Amendment 4, or no snapshot) is `unknown`, never `none`.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List

VERDICTS_REL = Path(".verifystack") / "verdicts"
SUMMARY_NAME = "verdict_summary.json"


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def collect(repo: Path, dest: Path) -> Dict[str, Any]:
    """Copy the verdict files of `repo` into `dest/verdicts/` and return the summary (also written to `dest`)."""
    src = Path(repo) / VERDICTS_REL
    rows: List[Dict[str, Any]] = []
    if src.is_dir():
        out = Path(dest) / "verdicts"
        for path in sorted(src.glob("*.json")):
            if path.name.endswith(".runner.json"):
                continue  # runner attestation records, not verdicts
            out.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out / path.name)
            doc = _read(path)
            if not isinstance(doc, dict):
                rows.append({"file": path.name, "readable": False})
                continue
            verifier = doc.get("verifier") if isinstance(doc.get("verifier"), dict) else {}
            rows.append(
                {
                    "file": path.name,
                    "readable": True,
                    "patch_id": doc.get("patch_id"),
                    "verdict": doc.get("verdict"),
                    "attested_by": verifier.get("attested_by"),
                    "verifier_tier": verifier.get("tier"),
                    "required_tier": doc.get("required_tier"),
                    "created_at": doc.get("created_at"),
                    "warnings": doc.get("warnings") if isinstance(doc.get("warnings"), list) else [],
                    "reasons": doc.get("verdict_reasons") if isinstance(doc.get("verdict_reasons"), list) else [],
                }
            )
    summary = {"files": len(rows), "verdicts": rows}
    Path(dest).mkdir(parents=True, exist_ok=True)
    (Path(dest) / SUMMARY_NAME).write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def final_verdict(summary: Any) -> Dict[str, Any]:
    """The latest readable verdict row of a trial summary, or {}."""
    rows = [r for r in (summary or {}).get("verdicts", []) if isinstance(r, dict) and r.get("readable")]
    rows.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("file") or "")))
    return rows[-1] if rows else {}


def summarize(results: List[Dict[str, Any]], snapshots: Path) -> List[Dict[str, Any]]:
    arms: Dict[str, Dict[str, Any]] = {}
    for rec in results:
        a = arms.setdefault(
            rec["arm"],
            {"arm": rec["arm"], "trials": 0, "unknown_trials": 0, "trials_with_verdict": 0, "verdict_files": 0,
             "final_attested_by": {}, "final_verdict": {}},
        )  # fmt: skip
        a["trials"] += 1
        path = Path(snapshots) / str(rec["task"]) / str(rec["arm"]) / str(rec["trial"]) / SUMMARY_NAME
        summary = _read(path)
        if not isinstance(summary, dict):
            a["unknown_trials"] += 1
            continue
        a["verdict_files"] += int(summary.get("files") or 0)
        final = final_verdict(summary)
        if final:
            a["trials_with_verdict"] += 1
            for key, field in (("final_attested_by", "attested_by"), ("final_verdict", "verdict")):
                value = str(final.get(field))
                a[key][value] = a[key].get(value, 0) + 1
    return [arms[k] for k in sorted(arms)]


def format_markdown(rows: List[Dict[str, Any]]) -> str:
    lines = [
        "",
        "## Verdict attestation",
        "",
        "Attestation mode of the pilot: in arm A2 the verifier is Claude Code's in-session subagent, so every verdict "
        "is `attested_by: self` (independence is self-declared, not attested by `vs`). The external-runner variant "
        "(`attested_by: vs`) is not part of this experiment (pre-pilot Amendment 4). `unknown` = no verdict summary "
        "in the snapshot.",
        "",
        "| Arm | Trials | Trials with a verdict | Verdict files | Final attested_by | Final verdict | Unknown |",
        "|---|---:|---:|---:|---|---|---:|",
    ]
    for a in rows:
        by = ", ".join(f"{k}: {v}" for k, v in sorted(a["final_attested_by"].items())) or "-"
        vd = ", ".join(f"{k}: {v}" for k, v in sorted(a["final_verdict"].items())) or "-"
        lines.append(
            f"| {a['arm']} | {a['trials']} | {a['trials_with_verdict']} | {a['verdict_files']} | {by} | {vd} | {a['unknown_trials']} |"
        )
    return "\n".join(lines)
