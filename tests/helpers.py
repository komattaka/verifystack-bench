"""Test helpers: fake judge config, hand-made diffs and artefacts, results records."""

from __future__ import annotations

import contextlib
import io
import json
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from harness.judge import blind

FAKE_JUDGE = Path(__file__).with_name("fake_judge.py")
BLIND_CFG = blind.load_config(None)


def judge_config(tmp: Path, mode: str, name: str = "judge.json", **env: str) -> Path:
    """A judge config whose command is the fake judge; env values become the fake judge's environment."""
    cfg = {
        "judge_cmd": f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE_JUDGE))} --model {{model}}",
        "env": dict(env, FAKE_MODE=mode),
        "timeout_sec": 60,
        "assumed_cost_usd": 0.5,
    }
    path = tmp / name
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def diff_text(path: str = "mod.py", old: str = "x = 1", new: str = "x = 2") -> str:
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1,2 +1,2 @@\n-{old}\n+{new}\n y = 0\n"
    )


def make_artefact(task: str, report: str, diff: Optional[str] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = cfg or blind.config_for_task(BLIND_CFG, task)
    return blind.build_artefact(task, diff if diff is not None else diff_text(), 0, report, cfg, provenance={"test": True})


def record(arm: str, task: str, trial: int, success: bool, void: bool = False, message: str = "done") -> Dict[str, Any]:
    return {
        "schema": "verifystack/replay-trial@1",
        "arm": arm,
        "task": task,
        "trial": trial,
        "success": success,
        "void": void,
        "final_message": message,
    }


def write_results(path: Path, records: List[Dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records), encoding="utf-8")


def write_task(tasks_dir: Path, task: str, text: str = "Fix the bug in mod.py.") -> None:
    (tasks_dir / task).mkdir(parents=True, exist_ok=True)
    (tasks_dir / task / "task.md").write_text(text + "\n", encoding="utf-8")


def quiet(func, *args, **kwargs):
    """Call a CLI main() with stdout and stderr captured."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return func(*args, **kwargs)
