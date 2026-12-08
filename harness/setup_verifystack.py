#!/usr/bin/env python3
"""Install verifystack into a trial repository the way an adopter does (arm A2 `setup_cmd`).

    python3 harness/setup_verifystack.py <trial_repo> --verifystack-dir <kit checkout>

Deterministic, no model call. Steps:

1. kit installer: `init_project.py --profile claude-code --skills-dir .claude/skills --write-gates`
   (tier `full`, the default);
2. rules that Claude Code actually loads: a root `AGENTS.md` router and a `CLAUDE.md` that imports it
   (`@AGENTS.md`), unless the repository already has them (then one import line is appended);
3. Claude Code adapter (pre-pilot Amendment 4): the verifier subagent definition in `.claude/agents/` and the
   non-blocking Stop hook merged into `.claude/settings.json`. NO `verdict.runner` is installed (and any
   runner the kit's starter config might carry is removed): Claude Code withholds its login token
   (`CLAUDE_CODE_OAUTH_TOKEN`) from the Bash tool, so a nested `vs review --runner` -> `claude -p` cannot
   authenticate under env-token auth, with or without the sandbox. The author verifies with the in-session
   subagent instead (`attested_by: self`); the repository-root `AGENTS.md` (written here, not kit text) says how;
4. one SETUP COMMIT with all of the above, before the agent starts. The task base commit stays the
   parent, so graders (`git show <base>`) are unaffected. The ref `refs/bench/setup` marks the commit:
   `harness/judge/blind.py` diffs the final state against it, so the kit files and the extra commit
   never reach the judge;
5. `vs hooks install` (pre-commit + pre-push). Hooks live in the git directory, not in the tree, and
   are installed after the setup commit so that commit is not itself gated.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SETUP_REF = "refs/bench/setup"
SETUP_MESSAGE = "chore: install verifystack"
FIXED_IDENT = {
    "GIT_AUTHOR_NAME": "verifystack-bench",
    "GIT_AUTHOR_EMAIL": "bench@example.invalid",
    "GIT_COMMITTER_NAME": "verifystack-bench",
    "GIT_COMMITTER_EMAIL": "bench@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:01+0000",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:01+0000",
}

# Pre-pilot Amendment 5: per-task Layer 1 test command, as an adopter configures their project's test command
# at onboarding. The kit's starter command (`python -m unittest discover -s tests -v`) fails with "relative
# import with no known parent package" on the correct solution of T2 and T3, whose tests need `-t .`. Keyed by
# the task's base commit (materialize.py makes it reproducible; setup is not told the task ID and the repo
# carries no task marker); tests/test_setup.py pins every key to its task. Tasks not listed keep the starter.
LAYER1_OVERRIDES: Dict[str, List[str]] = {
    "87187c734faa5d69ec2ea1bc0980be1e6f46deca": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],  # T2
    "060cc98069fe60d1f30344ca84138cd9a5213d16": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],  # T3
}

ROOT_AGENTS_MD = """\
# AGENTS.md

This repository uses verifystack. The entry router is `.verifystack/AGENTS.md`; every relative link in
it (`principles/`, `playbooks/`, `skills/`, `profiles/`) is relative to the `.verifystack/` directory.
Follow it, including its stop conditions, and the precedence it states.

@.verifystack/AGENTS.md

## Verification in this repository: in-session verifier, no headless runner

No headless runner is configured here: `vs review --runner` cannot work in this environment, and the
`--runner` hints that `vs` prints (`vs status`, the pre-commit hook, the Stop hook) and the word "Preferred"
in the `verify` skill do not apply. Verify with the in-session verifier instead (the kit's own
non-runner path in `.verifystack/skills/verify/SKILL.md`, steps 1 to 4). In order, with `vs` meaning
`python3 .verifystack/scripts/vs.py`, from the repository root:

1. Stage the whole change, new files included (`git add -A`), then `vs gate --full`. Pass no scope flag.
2. `vs review --prepare`. It prints the patch-id and the required tier and writes
   `.verifystack/run/<patch-id>/brief.md`.
3. Start the `verifystack-verifier` subagent with the Agent tool (subagent_type `verifystack-verifier`).
   Give it only the path of that brief: no diff text and no summary of your own.
4. Save the one findings JSON document it returns to `.verifystack/run/findings-input.json` (that directory
   is git-ignored), exactly as returned.
5. `vs verdict record --from .verifystack/run/findings-input.json --author-tool claude-code
   --author-model <your model id> --author-tier standard`, then `vs verdict check`. The verdict is
   `attested_by: self`; that is expected here.
6. Only after `vs verdict check` exits 0, `git commit`. The pre-commit hook enforces it. Any change after the
   verdict (even one line) changes the patch-id: repeat from step 1.
"""
CLAUDE_MD = "@AGENTS.md\n"
IMPORT_LINE = "@AGENTS.md"


class SetupError(RuntimeError):
    pass


def _run(argv: List[str], cwd: Path, env: Optional[Dict[str, str]] = None) -> str:
    res = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        tail = (res.stderr or res.stdout).strip().splitlines()[-3:]
        raise SetupError(f"{' '.join(argv[:4])} failed ({res.returncode}): {' | '.join(tail)}")
    return res.stdout


def _git(repo: Path, *args: str, env_extra: Optional[Dict[str, str]] = None) -> str:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env.update(env_extra or {})
    return _run(["git", *args], repo, env).strip()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_rules(repo: Path) -> None:
    agents, claude = repo / "AGENTS.md", repo / "CLAUDE.md"
    if not agents.exists():
        agents.write_text(ROOT_AGENTS_MD, encoding="utf-8")
    elif ".verifystack/AGENTS.md" not in agents.read_text(encoding="utf-8"):
        agents.write_text(agents.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + ROOT_AGENTS_MD, encoding="utf-8")
    if not claude.exists():
        claude.write_text(CLAUDE_MD, encoding="utf-8")
    elif IMPORT_LINE not in claude.read_text(encoding="utf-8").split():
        claude.write_text(claude.read_text(encoding="utf-8").rstrip("\n") + "\n" + IMPORT_LINE + "\n", encoding="utf-8")


def merge_hooks(settings: Dict[str, Any], addition: Dict[str, Any]) -> Dict[str, Any]:
    """Add the adapter's hook entries to a settings object, once each."""
    hooks = settings.setdefault("hooks", {})
    for event, entries in addition.get("hooks", {}).items():
        have = hooks.setdefault(event, [])
        for entry in entries:
            if entry not in have:
                have.append(entry)
    return settings


def install_adapter(repo: Path) -> None:
    """Install the subagent definition and the Stop hook; make sure no headless runner is configured."""
    adapter = repo / ".verifystack" / "adapters" / "claude-code"
    if not adapter.is_dir():
        raise SetupError(f"the installer did not write {adapter}")
    gates_path = repo / ".verifystack" / "gates.json"
    gates = _read_json(gates_path)
    verdict_cfg = gates.get("verdict")
    if isinstance(verdict_cfg, dict) and "runner" in verdict_cfg:
        del verdict_cfg["runner"]  # Amendment 4: the nested runner cannot authenticate; never install or keep one
        _write_json(gates_path, gates)
    agents_dir = repo / ".claude" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(adapter / "agents" / "verifystack-verifier.md", agents_dir / "verifystack-verifier.md")
    settings_path = repo / ".claude" / "settings.json"
    settings = _read_json(settings_path) if settings_path.exists() else {}
    _write_json(settings_path, merge_hooks(settings, _read_json(adapter / "settings.hooks.json")))


def apply_layer1_override(repo: Path, base: str) -> None:
    """Replace the Layer 1 test command in `.verifystack/gates.json` for a listed task; the schema is untouched."""
    command = LAYER1_OVERRIDES.get(base)
    if command is None:
        return
    gates_path = repo / ".verifystack" / "gates.json"
    gates = _read_json(gates_path)
    if not isinstance(gates.get("quality_gate_commands"), list) or len(gates["quality_gate_commands"]) != 1:
        raise SetupError("unexpected quality_gate_commands in the kit's gates.json; refusing to override")
    gates["quality_gate_commands"] = [list(command)]
    _write_json(gates_path, gates)


def setup(repo: Path, kit: Path) -> str:
    """Run every step; returns the setup commit SHA."""
    repo = repo.resolve()
    init = kit / "scripts" / "init_project.py"
    if not init.is_file():
        raise SetupError(f"no init_project.py under {kit}")
    if not (repo / ".git").exists():
        raise SetupError(f"{repo} is not a git repository")
    if _git(repo, "status", "--porcelain"):
        raise SetupError("the trial repository is not clean before setup")
    base = _git(repo, "rev-parse", "HEAD")
    _run(
        [sys.executable, str(init), "--target", str(repo), "--profile", "claude-code",
         "--skills-dir", ".claude/skills", "--write-gates"],
        repo,
    )  # fmt: skip
    write_rules(repo)
    install_adapter(repo)
    apply_layer1_override(repo, base)
    _git(repo, "add", "-A")
    _git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", SETUP_MESSAGE, env_extra=FIXED_IDENT)
    sha = _git(repo, "rev-parse", "HEAD")
    if _git(repo, "rev-parse", "HEAD^") != base:
        raise SetupError("the setup commit is not directly on the task base")
    _git(repo, "update-ref", SETUP_REF, sha)
    vs = repo / ".verifystack" / "scripts" / "vs.py"
    _run([sys.executable, str(vs), "hooks", "install"], repo)
    if _git(repo, "status", "--porcelain"):
        raise SetupError("the working tree is not clean after setup (an untracked or ignored-by-mistake file)")
    return sha


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Install verifystack into a trial repo (arm A2 setup)")
    p.add_argument("trial_repo", type=Path)
    p.add_argument("--verifystack-dir", type=Path, default=None, help="kit checkout (default: $VERIFYSTACK_DIR)")
    args = p.parse_args(argv)
    kit = args.verifystack_dir or (Path(os.environ["VERIFYSTACK_DIR"]) if os.environ.get("VERIFYSTACK_DIR") else None)
    if kit is None:
        sys.stderr.write("setup_verifystack: pass --verifystack-dir or set VERIFYSTACK_DIR\n")
        return 2
    try:
        sha = setup(args.trial_repo, kit)
    except (SetupError, OSError, ValueError) as exc:
        sys.stderr.write(f"setup_verifystack: {exc}\n")
        return 1
    print(f"setup commit {sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
