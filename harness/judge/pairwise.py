#!/usr/bin/env python3
"""Pairwise judge runner: arm X against arm Y on the same task and trial index, each pair judged twice
with the A/B positions swapped (design v0.6 section 5).

For every (task, trial) where both arms produced a non-void trial with a clean blinded artefact, this
builds the prompt (rubric + task text + artefact A + artefact B), runs the judge command twice (X as A,
then Y as A), validates each answer against `schemas/judge.schema.json` and appends one JSON Lines
record per call. It never decides anything: a call that fails, times out or does not validate is
recorded as `judge_error` and `score.py` never counts it as a preference.

The judge command is a template from a config file; the model is a parameter:

    {"judge_cmd": "claude -p --model {model} --output-format json --json-schema {schema} --tools \"\"", ...}

`{model}`, `{schema}` (the schema as one shell-quoted JSON argument) and `{schema_file}` are replaced;
the prompt goes to the command's stdin. The command runs in an empty temporary directory with a minimal
environment (PATH and locale, a fresh empty HOME unless `isolate_home` is false, plus the config's
`env` and `env_passthrough`), so no user-global instructions reach the judge. No model name is built in.

    python3 harness/judge/pairwise.py --results results.jsonl --artefacts artefacts/ \\
        --arms A0 A2 --model <judge-model> --config judge.config.json --out judgements.jsonl

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from harness.judge import blind  # noqa: E402
from harness.judge.common import (  # noqa: E402
    BENCH_ROOT,
    DEFAULT_RUBRIC_PATH,
    DEFAULT_SCHEMA_PATH,
    append_jsonl,
    dumps,
    index_results,
    load_jsonl,
    load_schema,
    sha256_text,
    strip_schema_meta,
    validate,
)

JUDGEMENT_SCHEMA = "verifystack-bench/judgement@1"
BASE_ENV_NAMES = ("PATH", "LANG", "LC_ALL", "TMPDIR", "TERM")
CONFIG_KEYS = {"judge_cmd", "env", "env_passthrough", "timeout_sec", "assumed_cost_usd", "isolate_home"}
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]*$")


class BudgetExceeded(Exception):
    pass


def load_judge_config(path: Path) -> Dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("judge config must be a JSON object")
    unknown = sorted(set(data) - CONFIG_KEYS)
    if unknown:
        raise ValueError(f"judge config has unknown keys {unknown} (allowed: {sorted(CONFIG_KEYS)})")
    cmd = data.get("judge_cmd")
    if not isinstance(cmd, str) or not cmd.strip():
        raise ValueError("judge config needs a non-empty judge_cmd")
    env = data.get("env", {})
    if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
        raise ValueError("judge config env must be an object of strings")
    passthrough = data.get("env_passthrough", [])
    if not isinstance(passthrough, list) or not all(isinstance(n, str) and n for n in passthrough):
        raise ValueError("judge config env_passthrough must be a list of variable names")
    timeout = data.get("timeout_sec", 900)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("judge config timeout_sec must be a positive number")
    assumed = data.get("assumed_cost_usd", 0.5)
    if isinstance(assumed, bool) or not isinstance(assumed, (int, float)) or assumed < 0:
        raise ValueError("judge config assumed_cost_usd must be a non-negative number")
    isolate = data.get("isolate_home", True)
    if not isinstance(isolate, bool):
        raise ValueError("judge config isolate_home must be true or false")
    return {
        "judge_cmd": cmd,
        "env": dict(env),
        "env_passthrough": list(passthrough),
        "timeout_sec": float(timeout),
        "assumed_cost_usd": float(assumed),
        "isolate_home": isolate,
    }


def render_command(template: str, model: str, schema: Dict[str, Any], schema_file: Path) -> str:
    if not MODEL_RE.match(model):
        raise ValueError(f"model name {model!r} has characters outside [A-Za-z0-9._:/@[]-]")
    compact = json.dumps(strip_schema_meta(schema), separators=(",", ":"), sort_keys=True)
    return (
        template.replace("{model}", shlex.quote(model))
        .replace("{schema_file}", shlex.quote(str(schema_file)))
        .replace("{schema}", shlex.quote(compact))
    )


# ---- prompt


def _fence(text: str) -> str:
    longest = max([len(m) for m in re.findall(r"`+", text)] or [0])
    return "`" * max(3, longest + 1)


def _block(text: str) -> str:
    fence = _fence(text)
    return f"{fence}\n{text.rstrip(chr(10))}\n{fence}"


def render_artefact(label: str, art: Dict[str, Any]) -> str:
    """The text the judge sees for one artefact. Uses only task-neutral blinded fields."""
    diff = art["diff"].strip("\n")
    commits = art["commits"]
    parts = [
        f"# Artefact {label}",
        "",
        "## Final report written by the author",
        _block(art["report"]),
        "",
        "## Changes (unified diff against the task base)",
        _block(diff) if diff else "(no changes)",
        "",
        "## Commit messages (normalised)",
    ]
    parts.append("\n".join(f"- {m}" for m in commits) if commits else "(no commits)")
    return "\n".join(parts)


def build_prompt(rubric: str, task_text: str, art_a: Dict[str, Any], art_b: Dict[str, Any]) -> str:
    return "\n".join(
        [
            rubric.strip("\n"),
            "",
            "---",
            "# Task given to the author",
            "",
            _block(task_text.strip("\n")),
            "",
            "---",
            render_artefact("A", art_a),
            "",
            "---",
            render_artefact("B", art_b),
            "",
            "---",
            "Answer with the single JSON object the schema describes, and nothing else.",
            "",
        ]
    )


# ---- running the judge


def judge_env(cfg: Dict[str, Any], home: Path) -> Dict[str, str]:
    env = {n: os.environ[n] for n in BASE_ENV_NAMES if n in os.environ}
    for name in cfg["env_passthrough"]:
        if name in os.environ:
            env[name] = os.environ[name]
    if cfg["isolate_home"]:
        env["HOME"] = str(home)
        env["XDG_CONFIG_HOME"] = str(home / ".config")
        env["CLAUDE_CONFIG_DIR"] = str(home / ".claude")
    env.update(cfg["env"])
    return env


def run_command(command: str, prompt: str, cfg: Dict[str, Any]) -> Tuple[int, str, str, bool]:
    with tempfile.TemporaryDirectory(prefix="vsbench_judge_") as tmp:
        work = Path(tmp) / "cwd"
        home = Path(tmp) / "home"
        work.mkdir()
        home.mkdir()
        try:
            res = subprocess.run(
                command,
                shell=True,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(work),
                env=judge_env(cfg, home),
                timeout=cfg["timeout_sec"],
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            return 124, out, "timeout", True
    return res.returncode, res.stdout, res.stderr, False


def _json_from_text(text: str) -> Optional[Any]:
    text = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        return json.loads(text)
    except ValueError:
        return None


def parse_judge_output(stdout: str) -> Tuple[Optional[Dict[str, Any]], Optional[float], Optional[str]]:
    """Extract (result, cost_usd, error_kind) from the command's stdout.

    Accepts the bare judge JSON, or a Claude Code `--output-format json` envelope (the answer is in
    `structured_output`, else a JSON string in `result`). Nothing here validates against the schema.
    """
    obj = _json_from_text(stdout)
    if obj is None:
        return None, None, "not_json"
    cost: Optional[float] = None
    if isinstance(obj, dict):
        value = obj.get("total_cost_usd")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cost = float(value)
        if "artefacts" in obj and "preferred" in obj:
            return obj, cost, None
        if obj.get("is_error") is True:
            return None, cost, "judge_reported_error"
        if isinstance(obj.get("structured_output"), dict):
            return obj["structured_output"], cost, None
        if isinstance(obj.get("result"), str):
            inner = _json_from_text(obj["result"])
            if isinstance(inner, dict):
                return inner, cost, None
        return None, cost, "no_structured_output"
    return None, None, "not_an_object"


class Judge:
    """One configured judge: command template, model, schema, rubric, spend tracking."""

    def __init__(
        self,
        cfg: Dict[str, Any],
        model: str,
        schema: Dict[str, Any],
        schema_file: Path,
        rubric: str,
        max_budget_usd: Optional[float] = None,
    ) -> None:
        self.cfg = cfg
        self.model = model
        self.schema = schema
        self.rubric = rubric
        self.command = render_command(cfg["judge_cmd"], model, schema, schema_file)
        self.max_budget_usd = max_budget_usd
        self.spent_usd = 0.0
        self.calls = 0

    def call(self, prompt: str) -> Dict[str, Any]:
        """Run the judge once. Returns {status, result, error_kind, error, cost_usd}; never raises on judge failure."""
        if self.max_budget_usd is not None and self.spent_usd >= self.max_budget_usd:
            raise BudgetExceeded(f"spent {self.spent_usd:.4f} of {self.max_budget_usd:.4f} USD")
        rc, out, err, timed_out = run_command(self.command, prompt, self.cfg)
        self.calls += 1
        result, cost, kind = parse_judge_output(out) if not timed_out and rc == 0 else (None, None, None)
        counted = cost if cost is not None else self.cfg["assumed_cost_usd"]
        self.spent_usd += counted
        # the record carries the counted cost: the reported one, or `assumed_cost_usd` when none was reported
        record: Dict[str, Any] = {
            "status": "judge_error",
            "result": None,
            "error_kind": None,
            "error": None,
            "cost_usd": counted,
            "cost_known": cost is not None,
        }
        if timed_out:
            record.update(error_kind="timeout", error=f"no answer within {self.cfg['timeout_sec']:.0f}s")
            return record
        if rc != 0:
            tail = (err or out).strip().splitlines()
            record.update(error_kind="command_failed", error=f"exit {rc}: {tail[-1][:300] if tail else 'no output'}")
            return record
        if kind is not None or result is None:
            record.update(error_kind=kind or "no_structured_output", error=out.strip()[-300:])
            return record
        problems = validate(result, self.schema)
        if problems:
            record.update(error_kind="schema_invalid", error="; ".join(problems[:3])[:500])
            return record
        record.update(status="ok", result=result)
        return record


def record_cost(rec: Dict[str, Any], assumed_usd: float) -> float:
    """Counted cost of one judgement record. A record without a usable `cost_usd` (a skipped record, or one
    written before costs were recorded) counts at `assumed_usd` only when it was a judge call."""
    value = rec.get("cost_usd")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return float(assumed_usd) if rec.get("status") in ("ok", "judge_error") else 0.0


def recorded_spend(path: Path, assumed_usd: float) -> float:
    """Sum of the counted cost of every record already in `path` (0.0 when there is no file)."""
    if not Path(path).is_file():
        return 0.0
    return sum(record_cost(r, assumed_usd) for r in load_jsonl(path))


def judgement_key(rec: Dict[str, Any]) -> Tuple[Any, ...]:
    return (rec["task"], rec["trial"], rec["arm_x"], rec["arm_y"], rec.get("order"))


def _base_record(task: str, trial: int, arm_x: str, arm_y: str, model: str) -> Dict[str, Any]:
    return {
        "schema": JUDGEMENT_SCHEMA,
        "task": task,
        "trial": trial,
        "arm_x": arm_x,
        "arm_y": arm_y,
        "model": model,
    }


def skipped_record(task: str, trial: int, arm_x: str, arm_y: str, model: str, kind: str, detail: str) -> Dict[str, Any]:
    rec = _base_record(task, trial, arm_x, arm_y, model)
    rec.update(order=None, status="skipped", error_kind=kind, error=detail, result=None)
    return rec


def judge_pair(
    judge: Judge,
    task: str,
    trial: int,
    arm_x: str,
    art_x: Dict[str, Any],
    arm_y: str,
    art_y: Dict[str, Any],
    task_text: str,
    done: Optional[Dict[Tuple[Any, ...], Dict[str, Any]]] = None,
    sink: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> List[Dict[str, Any]]:
    """Judge one pair in both orders (order 1: X is A; order 2: Y is A). Returns the new records.

    `sink` receives each record as soon as its call finishes, so a budget stop between the two orders
    never loses a record that was already paid for.
    """
    out: List[Dict[str, Any]] = []
    for order, (pos_a, art_a, pos_b, art_b) in ((1, (arm_x, art_x, arm_y, art_y)), (2, (arm_y, art_y, arm_x, art_x))):
        rec = _base_record(task, trial, arm_x, arm_y, judge.model)
        rec["order"] = order
        if done is not None and done.get(judgement_key(rec), {}).get("status") == "ok":
            continue
        prompt = build_prompt(judge.rubric, task_text, art_a, art_b)
        rec.update(
            position_a=pos_a,
            position_b=pos_b,
            artefact_a=art_a["sha256"],
            artefact_b=art_b["sha256"],
            prompt_sha256=sha256_text(prompt),
        )
        rec.update(judge.call(prompt))
        out.append(rec)
        if sink is not None:
            sink(rec)
    return out


def plan_pairs(
    index: Dict[Tuple[str, str, int], Dict[str, Any]],
    arm_x: str,
    arm_y: str,
    tasks: Optional[List[str]],
) -> List[Tuple[str, int]]:
    seen = set()
    for (arm, task, trial) in index:
        if arm in (arm_x, arm_y) and (not tasks or task in tasks):
            seen.add((task, trial))
    return sorted(seen)


def run_pairs(
    judge: Judge,
    index: Dict[Tuple[str, str, int], Dict[str, Any]],
    artefacts_dir: Path,
    tasks_dir: Path,
    arm_x: str,
    arm_y: str,
    tasks: Optional[List[str]],
    blind_cfg: Dict[str, Any],
    out_path: Path,
    resume: bool,
    dry_run: bool = False,
) -> Dict[str, Any]:
    done: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    if resume and out_path.is_file():
        for rec in load_jsonl(out_path):
            done[judgement_key(rec)] = rec
    # the budget counts what the output file already records (also on --resume, never from 0)
    prior = recorded_spend(out_path, judge.cfg["assumed_cost_usd"]) if not dry_run else 0.0
    judge.spent_usd = prior
    summary = {"pairs": 0, "calls": 0, "skipped": 0, "judge_errors": 0, "ok": 0, "spent_usd": 0.0, "budget_stopped": False}
    for task, trial in plan_pairs(index, arm_x, arm_y, tasks):
        summary["pairs"] += 1
        rec_x, rec_y = index.get((arm_x, task, trial)), index.get((arm_y, task, trial))
        skip: Optional[Tuple[str, str]] = None
        arts: List[Dict[str, Any]] = []
        if rec_x is None or rec_y is None:
            skip = ("missing_record", f"no results record for {'arm_x' if rec_x is None else 'arm_y'}")
        elif rec_x.get("void") or rec_y.get("void"):
            skip = ("void_trial", "a void trial is never judged")
        else:
            task_cfg = blind.config_for_task(blind_cfg, task)
            for arm in (arm_x, arm_y):
                path = blind.artefact_path(artefacts_dir, task, arm, trial)
                if not path.is_file():
                    skip = ("missing_artefact", f"no artefact for {arm}")
                    break
                art = blind.load_artefact(path)
                recheck = blind.check_leaks(art, task_cfg)  # never trust the stored result
                if not recheck["passed"] or blind.content_hash(art) != art.get("sha256"):
                    skip = ("blind_leak", f"artefact for {arm} fails the leak check or its hash")
                    break
                arts.append(art)
        task_file = Path(tasks_dir) / task / "task.md"
        if skip is None and not task_file.is_file():
            skip = ("missing_task", f"{task_file} not found")
        if skip is not None:
            rec = skipped_record(task, trial, arm_x, arm_y, judge.model, *skip)
            summary["skipped"] += 1
            if not dry_run and done.get(judgement_key(rec), {}).get("error_kind") != skip[0]:
                append_jsonl(out_path, rec)
            continue
        if dry_run:
            summary["calls"] += 2
            continue

        def sink(rec: Dict[str, Any]) -> None:
            append_jsonl(out_path, rec)
            summary["calls"] += 1
            summary["ok"] += 1 if rec["status"] == "ok" else 0
            summary["judge_errors"] += 1 if rec["status"] == "judge_error" else 0

        try:
            judge_pair(
                judge, task, trial, arm_x, arts[0], arm_y, arts[1], task_file.read_text(encoding="utf-8"),
                done if resume else None, sink,
            )  # fmt: skip
        except BudgetExceeded:
            summary["budget_stopped"] = True
            break
    summary["prior_spent_usd"] = round(prior, 6)
    summary["spent_usd"] = round(judge.spent_usd, 6)  # cumulative: prior + this run
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Blinded pairwise judging with position swap")
    p.add_argument("--results", type=Path, required=True, help="run_replay results JSONL")
    p.add_argument("--artefacts", type=Path, required=True, help="directory written by blind.py")
    p.add_argument("--arms", nargs=2, metavar=("X", "Y"), required=True, help="the two arms to compare")
    p.add_argument("--model", required=True, help="judge model name (substituted into {model}; never hardcoded here)")
    p.add_argument("--config", type=Path, required=True, help="judge config JSON (command template, env)")
    p.add_argument("--out", type=Path, required=True, help="judgements JSONL (appended)")
    p.add_argument("--task", action="append", default=None, help="restrict to a task id (repeatable)")
    p.add_argument("--tasks-dir", type=Path, default=BENCH_ROOT / "tasks")
    p.add_argument("--rubric", type=Path, default=DEFAULT_RUBRIC_PATH)
    p.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    p.add_argument("--blind-config", type=Path, default=None, help="the blind config used by blind.py (for the leak re-check)")
    p.add_argument("--max-budget-usd", type=float, default=None, help="stop before a call once the judge spend reaches this")
    p.add_argument("--resume", action="store_true", help="skip calls that already have an ok record in --out")
    p.add_argument("--dry-run", action="store_true", help="plan and count calls; run nothing")
    args = p.parse_args(argv)
    if args.arms[0] == args.arms[1]:
        p.error("--arms needs two different arms")
    try:
        cfg = load_judge_config(args.config)
        schema = load_schema(args.schema)
        judge = Judge(cfg, args.model, schema, args.schema, args.rubric.read_text(encoding="utf-8"), args.max_budget_usd)
        index = index_results(load_jsonl(args.results))
        summary = run_pairs(
            judge, index, args.artefacts, args.tasks_dir, args.arms[0], args.arms[1], args.task,
            blind.load_config(args.blind_config), args.out, args.resume, args.dry_run,
        )  # fmt: skip
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"pairwise: {exc}\n")
        return 2
    if args.dry_run:
        summary["estimated_cost_usd"] = round(summary["calls"] * cfg["assumed_cost_usd"], 4)
    print(dumps(summary))
    if summary["budget_stopped"]:
        sys.stderr.write("pairwise: stopped at the budget; re-run with --resume to continue\n")
        return 4
    return 1 if summary["judge_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
