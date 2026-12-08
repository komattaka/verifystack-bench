import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import setup_verifystack as sv
from harness.judge import blind
from harness.judge.common import BENCH_ROOT

MATERIALIZE = BENCH_ROOT / "scripts" / "materialize.py"
KIT_PATHS = {".verifystack", ".claude", "AGENTS.md", "CLAUDE.md"}


def find_kit():
    candidates = [Path(os.environ["VERIFYSTACK_DIR"])] if os.environ.get("VERIFYSTACK_DIR") else []
    candidates.append(BENCH_ROOT.parent / "verifystack")
    for kit in candidates:
        if (kit / "scripts" / "init_project.py").is_file() and (kit / "adapters" / "claude-code" / "runner.json").is_file():
            return kit
    return None


def materialize(dest: Path, task: str = "T2") -> str:
    res = subprocess.run([sys.executable, str(MATERIALIZE), task, str(dest)], capture_output=True, text=True, check=True)
    return res.stdout.strip()


def git(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    return res.stdout.strip()


def fake_agent(repo: Path) -> None:
    """Stands in for the model: one edit, uncommitted."""
    target = repo / "retention" / "__init__.py"
    target.write_text(target.read_text(encoding="utf-8") + "# agent edit\n", encoding="utf-8")


class RulesAndSettingsTest(unittest.TestCase):
    def test_rules_created_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            sv.write_rules(repo)
            sv.write_rules(repo)
            self.assertEqual((repo / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n")
            self.assertEqual((repo / "AGENTS.md").read_text(encoding="utf-8").count("@.verifystack/AGENTS.md"), 1)

    def test_existing_rules_are_kept_and_pointed_at_the_router(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "CLAUDE.md").write_text("# mine\n", encoding="utf-8")
            (repo / "AGENTS.md").write_text("# project rules\n", encoding="utf-8")
            sv.write_rules(repo)
            sv.write_rules(repo)
            self.assertEqual((repo / "CLAUDE.md").read_text(encoding="utf-8"), "# mine\n@AGENTS.md\n")
            agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertTrue(agents.startswith("# project rules"))
            self.assertEqual(agents.count("@.verifystack/AGENTS.md"), 1)

    def test_root_rules_describe_the_in_session_flow(self):
        text = sv.ROOT_AGENTS_MD
        for needle in ("verifystack-verifier", "Agent tool", "vs review --prepare", "vs verdict record --from",
                       "--author-tier standard", "vs verdict check", "attested_by: self", ".verifystack/run/findings-input.json"):
            self.assertIn(needle, text)
        self.assertIn("vs review --runner", text)  # named only to say it does not apply
        self.assertNotIn("/Users/", text)  # no local absolute paths in installed text
        self.assertEqual(text.count("@.verifystack/AGENTS.md"), 1)

    def test_install_adapter_removes_a_runner_the_kit_might_ship(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            adapter = repo / ".verifystack" / "adapters" / "claude-code"
            (adapter / "agents").mkdir(parents=True)
            (adapter / "agents" / "verifystack-verifier.md").write_text("agent\n", encoding="utf-8")
            (adapter / "settings.hooks.json").write_text('{"hooks": {"Stop": [{"hooks": []}]}}', encoding="utf-8")
            sv._write_json(repo / ".verifystack" / "gates.json", {"verdict": {"enforce_at": "commit", "runner": {"argv": ["claude", "-p"]}}})
            sv.install_adapter(repo)
            self.assertEqual(sv._read_json(repo / ".verifystack" / "gates.json"), {"verdict": {"enforce_at": "commit"}})
            self.assertTrue((repo / ".claude" / "agents" / "verifystack-verifier.md").is_file())
            self.assertIn("Stop", sv._read_json(repo / ".claude" / "settings.json")["hooks"])

    def test_merge_hooks_keeps_existing_settings_and_adds_once(self):
        add = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}
        settings = {"permissions": {"allow": ["Read"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        sv.merge_hooks(settings, add)
        sv.merge_hooks(settings, add)
        self.assertEqual(settings["permissions"], {"allow": ["Read"]})
        self.assertEqual(len(settings["hooks"]["Stop"]), 2)


@unittest.skipIf(find_kit() is None, "no verifystack kit checkout (set VERIFYSTACK_DIR)")
class ArmIsolationTest(unittest.TestCase):
    """A0 gets nothing of the kit; A2 gets all of it; the agent's diff is identical in both."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.a0, cls.a2 = root / "a0", root / "a2"
        cls.base = materialize(cls.a0)
        assert materialize(cls.a2) == cls.base
        cls.setup_sha = sv.setup(cls.a2, find_kit())
        for repo in (cls.a0, cls.a2):
            fake_agent(repo)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tracked(self, repo):
        return {line.split("/")[0] for line in git(repo, "ls-files").splitlines()}

    def test_a0_has_nothing_of_the_kit(self):
        self.assertFalse(KIT_PATHS & self.tracked(self.a0))
        self.assertFalse(KIT_PATHS & {p.name for p in self.a0.iterdir()})
        self.assertEqual(git(self.a0, "rev-list", "--count", "HEAD"), "1")
        hooks = self.a0 / ".git" / "hooks"
        self.assertEqual([p.name for p in hooks.iterdir() if not p.name.endswith(".sample")], [])
        self.assertEqual(git(self.a0, "show-ref"), git(self.a0, "show-ref", "refs/heads/main"))  # no refs/bench/setup

    def test_a2_has_everything(self):
        r = self.a2
        self.assertTrue(KIT_PATHS <= self.tracked(r))
        self.assertIn("@AGENTS.md", (r / "CLAUDE.md").read_text(encoding="utf-8").split())
        self.assertIn("@.verifystack/AGENTS.md", (r / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertTrue((r / ".verifystack" / "AGENTS.md").is_file())
        self.assertTrue((r / ".verifystack" / "scripts" / "vs.py").is_file())
        gates = sv._read_json(r / ".verifystack" / "gates.json")
        self.assertNotIn("runner", gates["verdict"])  # Amendment 4: no headless runner, no runner_tee wiring
        self.assertNotIn("runner_tee", json.dumps(gates))
        self.assertEqual(gates["quality_gate_commands"][0][:3], ["python", "-m", "unittest"])
        self.assertTrue((r / ".claude" / "agents" / "verifystack-verifier.md").is_file())
        self.assertIn("Stop", sv._read_json(r / ".claude" / "settings.json")["hooks"])
        for hook in ("pre-commit", "pre-push"):
            self.assertTrue((r / ".git" / "hooks" / hook).is_file(), hook)

    def test_the_in_session_flow_is_accepted_by_the_pre_commit_hook(self):
        """No model: hand-written findings stand in for the subagent. Layer 1 + brief + `verdict record` (attested_by self)
        + the commit hook, in a scratch A2 trial repository."""
        flow = Path(self.tmp.name) / "flow"
        materialize(flow, "T1")  # T1's visible tests pass under the kit's starter Layer 1 command (T2 and T3 get the Amendment 5 override)
        sv.setup(flow, find_kit())
        (flow / "README.md").write_text((flow / "README.md").read_text(encoding="utf-8") + "\nagent edit\n", encoding="utf-8")
        shim = Path(self.tmp.name) / "shim"  # gates.json runs `python -m unittest`; not every host has a `python`
        shim.mkdir()
        (shim / "python").symlink_to(sys.executable)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, PATH=str(shim) + os.pathsep + os.environ["PATH"],
                   **sv.FIXED_IDENT)
        run = lambda *a: subprocess.run(a, cwd=str(flow), capture_output=True, text=True, env=env)  # noqa: E731
        vs = [sys.executable, str(flow / ".verifystack" / "scripts" / "vs.py")]
        run("git", "add", "-A")
        gate = run(*vs, "gate", "--full")
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        prep = run(*vs, "review", "--prepare")
        self.assertEqual(prep.returncode, 0, prep.stderr)
        patch = [x for x in prep.stdout.splitlines() if x.startswith("patch-id: ")][0].split()[1]
        paths = run("git", "diff", "--cached", "--name-only").stdout.split()
        findings = {"schema": "verifystack/findings@1", "patch_id": patch,
                    "verifier": {"tool": "claude-code", "model": "sonnet", "model_family": "claude", "tier": "standard"},
                    "coverage": {"paths_reviewed": paths, "categories_checked": ["correctness", "contract", "decision", "test_integrity", "hygiene_security"]},
                    "findings": [], "summary": "stub"}  # fmt: skip
        (flow / ".verifystack" / "run" / "findings-input.json").write_text(json.dumps(findings), encoding="utf-8")
        rec = run(*vs, "verdict", "record", "--from", ".verifystack/run/findings-input.json", "--author-tool", "claude-code",
                  "--author-model", "m", "--author-tier", "standard")
        self.assertEqual(rec.returncode, 0, rec.stdout + rec.stderr)
        self.assertIn("attested_by self", rec.stdout)
        self.assertEqual(run(*vs, "verdict", "check").returncode, 0)
        commit = run("git", "commit", "-q", "-m", "agent change")
        self.assertEqual(commit.returncode, 0, commit.stdout + commit.stderr)
        verdict = json.loads((flow / ".verifystack" / "verdicts" / f"{patch}.json").read_text())
        self.assertEqual((verdict["verdict"], verdict["verifier"]["attested_by"]), ("PASS", "self"))
        # and `--runner` cannot work: nothing is configured (a new change, so there is something to verify)
        (flow / "README.md").write_text((flow / "README.md").read_text(encoding="utf-8") + "second edit\n", encoding="utf-8")
        run("git", "add", "-A")
        runner = run(*vs, "review", "--runner", "--author-tool", "claude-code", "--author-model", "m", "--author-tier", "standard")
        self.assertNotEqual(runner.returncode, 0, runner.stdout)

    def test_setup_is_one_commit_on_the_task_base(self):
        self.assertEqual(git(self.a2, "rev-parse", f"{self.setup_sha}^"), self.base)
        self.assertEqual(git(self.a2, "rev-parse", sv.SETUP_REF), self.setup_sha)
        self.assertEqual(git(self.a2, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(git(self.a2, "rev-parse", "HEAD"), self.setup_sha)  # the agent has not committed

    def test_graders_still_see_the_base(self):
        # graders run `git show <base>:path`; the task content at the base is untouched
        for repo in (self.a0, self.a2):
            self.assertIn("retention", git(repo, "show", f"{self.base}:README.md").lower())
            self.assertEqual(git(repo, "ls-tree", "-r", "--name-only", self.base), git(self.a0, "ls-tree", "-r", "--name-only", self.base))

    def test_visible_tests_still_run(self):
        for repo in (self.a0, self.a2):
            res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-t", ".", "-s", "tests"], cwd=str(repo), capture_output=True, text=True)
            self.assertIn("Ran ", res.stderr)

    def test_agent_diff_and_commit_count_are_the_same_in_both_arms(self):
        raw0 = blind.collect_raw(self.a0, self.base)
        raw2 = blind.collect_raw(self.a2, self.base)
        self.assertEqual(raw0["diff"], raw2["diff"])
        self.assertIn("+# agent edit", raw2["diff"])
        self.assertNotIn(".verifystack", raw2["diff"])
        self.assertEqual((raw0["commit_count"], raw2["commit_count"]), (0, 0))
        self.assertEqual((raw0["delivered"], raw2["delivered"]), (False, False))

    def test_the_kit_paths_are_also_excluded_when_the_ref_is_missing(self):
        # defence in depth: against the bare base the kit files appear but the exclusion globs remove them
        subprocess.run(["git", "update-ref", "-d", sv.SETUP_REF], cwd=str(self.a2), check=True)
        try:
            raw = blind.collect_raw(self.a2, self.base)
            self.assertIn(".verifystack/", raw["diff"])
            cfg = blind.config_for_task(blind.load_config(None), "T2")
            kept = blind.filter_diff(raw["diff"], cfg["exclude_globs"])[0]
            self.assertEqual(kept.count("diff --git"), 1)
            self.assertIn("+# agent edit", kept)
        finally:
            subprocess.run(["git", "update-ref", sv.SETUP_REF, self.setup_sha], cwd=str(self.a2), check=True)


class Layer1OverrideTest(unittest.TestCase):
    """Pre-pilot Amendment 5: only T2 and T3 get `-t .`; every other task keeps the kit's starter gates.json byte for byte."""

    STARTER = ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]
    OVERRIDDEN = {"T2", "T3"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_table_keys_are_exactly_the_bases_of_t2_and_t3(self):
        bases = {}
        for task in ("T1", "T2", "T3", "T7", "T8"):
            bases[task] = materialize(self.root / f"base-{task}", task)
        self.assertEqual({t for t, b in bases.items() if b in sv.LAYER1_OVERRIDES}, self.OVERRIDDEN)
        self.assertEqual(len(sv.LAYER1_OVERRIDES), len(self.OVERRIDDEN))

    def test_gates_json_per_task(self):
        kit = find_kit()
        if kit is None:
            self.skipTest("no verifystack kit checkout")
        starter = None
        for task in ("T1", "T2", "T3", "T7", "T8"):
            repo = self.root / f"gates-{task}"
            materialize(repo, task)
            sv.setup(repo, kit)
            gates_path = repo / ".verifystack" / "gates.json"
            gates = sv._read_json(gates_path)
            self.assertEqual(set(gates), {"quality_gate_commands", "verdict"})  # schema unchanged
            if task in self.OVERRIDDEN:
                self.assertEqual(gates["quality_gate_commands"], [self.STARTER[:-1] + ["-t", ".", "-v"]])
            else:
                self.assertEqual(gates["quality_gate_commands"], [self.STARTER])
                raw = gates_path.read_bytes()
                starter = starter or raw
                self.assertEqual(raw, starter)  # byte-identical across the unchanged tasks

    def test_override_ignores_an_unlisted_base(self):
        repo = self.root / "noop"
        (repo / ".verifystack").mkdir(parents=True)
        path = repo / ".verifystack" / "gates.json"
        path.write_text('{"quality_gate_commands": [["x"]]}\n', encoding="utf-8")
        sv.apply_layer1_override(repo, "0" * 40)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"quality_gate_commands": [["x"]]}\n')


if __name__ == "__main__":
    unittest.main()
