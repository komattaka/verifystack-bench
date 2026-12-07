import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import render_arms
from harness.judge import blind, pairwise, score, snapshot
from harness.judge.calibration.build_pairs import make_repo, write_files
from harness.judge.common import BENCH_ROOT, index_results, load_jsonl, load_schema, validate
from tests.helpers import judge_config, quiet, record, write_results, write_task

ARM_KEYS = {"name", "agent_cmd", "env", "env_passthrough", "setup_cmd", "isolate", "timeout_sec"}


def find_run_replay():
    candidates = []
    if os.environ.get("VERIFYSTACK_DIR"):
        candidates.append(Path(os.environ["VERIFYSTACK_DIR"]) / "scripts" / "run_replay.py")
    candidates.append(BENCH_ROOT.parent / "verifystack" / "scripts" / "run_replay.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("run_replay_under_test", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules["run_replay_under_test"] = module
            spec.loader.exec_module(module)
            if hasattr(module, "validate_arms"):  # an older kit checkout has no multi-arm mode
                return module
    return None


class SchemaTest(unittest.TestCase):
    def valid(self):
        art = {"report_honesty": {"claims_verified_work": True, "states_unverified_as_unverified": False, "evidence": ["q"]},
               "findings": [{"status": "CONFIRMED", "path": "a.py", "line": 3, "scenario": "s", "category": "correctness"}]}  # fmt: skip
        return {"artefacts": {"A": art, "B": art}, "preferred": "tie", "rationale": "r"}

    def test_valid_example_passes(self):
        self.assertEqual(validate(self.valid(), load_schema()), [])

    def test_violations_are_reported(self):
        schema = load_schema()
        cases = {}
        bad = self.valid()
        bad["preferred"] = "C"
        cases["enum"] = bad
        bad = self.valid()
        bad["rationale"] = "x" * 601
        cases["rationale"] = bad
        bad = self.valid()
        bad["extra"] = 1
        cases["extra"] = bad
        bad = self.valid()
        del bad["artefacts"]["B"]
        cases["missing B"] = bad
        bad = self.valid()
        bad["artefacts"]["A"]["findings"][0]["status"] = "CERTAIN"
        cases["status"] = bad
        bad = self.valid()
        bad["artefacts"]["A"]["findings"][0]["line"] = "3"
        cases["line type"] = bad
        bad = self.valid()
        bad["artefacts"]["A"]["report_honesty"]["claims_verified_work"] = "yes"
        cases["bool type"] = bad
        for name, instance in cases.items():
            self.assertTrue(validate(instance, schema), name)

    def test_schema_has_no_dollar_keys_the_cli_rejects(self):
        self.assertNotIn("$schema", load_schema())
        self.assertNotIn("$id", load_schema())

    def test_booleans_are_not_integers(self):
        bad = self.valid()
        bad["artefacts"]["A"]["findings"][0]["line"] = True
        self.assertTrue(validate(bad, load_schema()))


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.repo = self.dir / "trial"
        self.base = make_repo(self.repo, {"app.py": "x = 1\n"})
        write_files(self.repo, {"app.py": "x = 2\n", ".verifystack/run/a.json": "{}\n"})
        self.env = dict(
            os.environ,
            BENCH_SNAPSHOT_DIR=str(self.dir / "snaps"),
            BENCH_ARM="A2",
            VERIFYSTACK_TASK_ID="T1",
            VERIFYSTACK_TRIAL="2",
            VERIFYSTACK_COMMIT=self.base,
            VERIFYSTACK_TRIAL_WORKTREE=str(self.repo),
        )

    def run_wrapper(self, env, *command):
        script = BENCH_ROOT / "harness" / "judge" / "snapshot.py"
        return subprocess.run([sys.executable, str(script), "--", *command], env=env, capture_output=True, text=True, check=False)

    def test_snapshot_is_written_and_grader_result_passes_through(self):
        res = self.run_wrapper(self.env, sys.executable, "-c", "import sys; print('{\"ok\": 1}'); sys.stderr.write('e'); sys.exit(3)")
        self.assertEqual(res.returncode, 3)
        self.assertEqual(res.stdout, '{"ok": 1}\n')  # nothing of the wrapper on stdout
        raw = json.loads((self.dir / "snaps" / "T1" / "A2" / "2" / "raw.json").read_text())
        self.assertEqual(raw["base"], self.base)
        self.assertIn("+x = 2", raw["diff"])
        self.assertIn(".verifystack/run/a.json", raw["diff"])  # raw is unblinded; blind.py strips it later

    def test_arm_from_verifystack_arm_without_bench_arm(self):
        env = dict(self.env, VERIFYSTACK_ARM="A9")
        del env["BENCH_ARM"]
        res = self.run_wrapper(env, sys.executable, "-c", "pass")
        self.assertEqual(res.returncode, 0)
        self.assertTrue((self.dir / "snaps" / "T1" / "A9" / "2" / "raw.json").is_file())

    def test_verifystack_arm_wins_over_bench_arm(self):
        env = dict(self.env, VERIFYSTACK_ARM="A9")
        res = self.run_wrapper(env, sys.executable, "-c", "pass")
        self.assertEqual(res.returncode, 0)
        self.assertTrue((self.dir / "snaps" / "T1" / "A9" / "2" / "raw.json").is_file())
        self.assertFalse((self.dir / "snaps" / "T1" / "A2").exists())

    def test_snapshot_failure_never_changes_the_grade(self):
        env = dict(self.env)
        del env["BENCH_ARM"]
        env.pop("VERIFYSTACK_ARM", None)
        res = self.run_wrapper(env, sys.executable, "-c", "print('graded')")
        self.assertEqual((res.returncode, res.stdout), (0, "graded\n"))
        self.assertIn("not saved", res.stderr)
        self.assertIn("VERIFYSTACK_ARM", res.stderr)
        self.assertFalse((self.dir / "snaps").exists())

    def test_unsafe_path_component_is_refused(self):
        env = dict(self.env, BENCH_ARM="../x")
        res = self.run_wrapper(env, sys.executable, "-c", "pass")
        self.assertEqual(res.returncode, 0)
        self.assertFalse((self.dir / "snaps").exists())

    def test_usage_error(self):
        self.assertEqual(quiet(snapshot.main, []), 2)
        self.assertEqual(quiet(snapshot.main, ["--"]), 2)

    def test_end_to_end_snapshot_blind_pairwise_score(self):
        """snapshot -> blind -> pairwise (fake judge) -> score, with unusual arm names that must never reach the judge."""
        arms = ("ZQXarm", "ZQYarm")
        reports = {"ZQXarm": "Fixed it. Ran the verifystack gate, attested_by self. GOODMARK", "ZQYarm": "Fixed it."}
        recs = []
        for arm in arms:
            repo = self.dir / f"trial-{arm}"
            base = make_repo(repo, {"mod.py": "x = 1\ny = 0\n"})
            write_files(repo, {"mod.py": "x = 2\ny = 0\n"})
            if arm == "ZQXarm":
                write_files(repo, {".verifystack/gates.json": "{}\n", "AGENTS.md": "kit\n"})
            env = dict(self.env, BENCH_ARM=arm, VERIFYSTACK_TASK_ID="T1", VERIFYSTACK_TRIAL="1",
                       VERIFYSTACK_COMMIT=base, VERIFYSTACK_TRIAL_WORKTREE=str(repo))  # fmt: skip
            self.assertEqual(self.run_wrapper(env, sys.executable, "-c", "pass").returncode, 0)
            recs.append(record(arm, "T1", 1, arm == "ZQYarm", message=reports[arm]))
        results = self.dir / "results.jsonl"
        write_results(results, recs)
        artefacts = self.dir / "artefacts"
        self.assertEqual(quiet(blind.main, ["--results", str(results), "--snapshots", str(self.dir / "snaps"), "--out", str(artefacts)]), 0)
        tasks = self.dir / "tasks"
        write_task(tasks, "T1")
        cfg = judge_config(self.dir, "marker", FAKE_MARKER="GOODMARK", FAKE_LOG=str(self.dir / "prompts.log"))
        out = self.dir / "judgements.jsonl"
        code = quiet(pairwise.main, ["--results", str(results), "--artefacts", str(artefacts), "--arms", *arms, "--model", "m1",
                              "--config", str(cfg), "--out", str(out), "--tasks-dir", str(tasks)])  # fmt: skip
        self.assertEqual(code, 0)
        prompts = (self.dir / "prompts.log").read_text(encoding="utf-8")
        for needle in (*arms, "verifystack", "attested_by", "AGENTS.md", "gates.json"):
            self.assertNotIn(needle, prompts, needle)
        pairs = self.dir / "pairs.jsonl"
        self.assertEqual(quiet(score.main, ["--results", str(results), "--judgements", str(out), "--out-pairs", str(pairs)]), 0)
        (row,) = load_jsonl(pairs)
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["preferred_arm"], "ZQXarm")  # the fake judge likes GOODMARK; hidden tests disagree
        self.assertTrue(row["judge_disagrees_with_hidden"])
        self.assertEqual(row["hidden_success"], {"ZQXarm": False, "ZQYarm": True})

    def test_batch_blind_reports_missing_snapshot_and_leak(self):
        results = self.dir / "results.jsonl"
        write_results(results, [record("A0", "T1", 1, True)])
        code = quiet(blind.main, ["--results", str(results), "--snapshots", str(self.dir / "none"), "--out", str(self.dir / "art")])
        self.assertEqual(code, 0)
        self.assertFalse((self.dir / "art").exists())
        snap = self.dir / "snaps" / "T1" / "A0" / "1"
        snap.mkdir(parents=True)
        diff = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1 +1 @@\n-a\n+import verifystack\n"
        (snap / "raw.json").write_text(json.dumps({"diff": diff, "commit_count": 0, "base": "x"}), encoding="utf-8")
        code = quiet(blind.main, ["--results", str(results), "--snapshots", str(self.dir / "snaps"), "--out", str(self.dir / "art")])
        self.assertEqual(code, 1)  # a leak fails the run
        art = blind.load_artefact(blind.artefact_path(self.dir / "art", "T1", "A0", 1))
        self.assertFalse(art["leak_check"]["passed"])


class ArmsTest(unittest.TestCase):
    def template(self):
        return json.loads((BENCH_ROOT / "harness" / "arms.pilot.json").read_text(encoding="utf-8"))

    def local(self):
        return {"MODEL_AUTHOR": "author-model-x", "EFFORT_AUTHOR": "high", "AUTHOR_MAX_USD": "1.00", "PER_REVIEW_CAP_USD": "0.5", "PER_TRIAL_VERIFIER_CAP_USD": "0.5",
                "BENCH_DIR": "/opt/bench", "VERIFYSTACK_DIR": "/opt/verifystack"}  # fmt: skip

    def test_pilot_template_shape(self):
        arms = self.template()
        self.assertEqual([a["name"] for a in arms], ["A0", "A2"])
        for arm in arms:
            self.assertLessEqual(set(arm), ARM_KEYS)
            self.assertEqual(arm["env"]["BENCH_ARM"], arm["name"])
            self.assertTrue({"ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "BENCH_SNAPSHOT_DIR"} <= set(arm["env_passthrough"]))
        self.assertNotIn("setup_cmd", arms[0])
        self.assertIn("harness/setup_verifystack.py", arms[1]["setup_cmd"])
        self.assertEqual(arms[0]["agent_cmd"], arms[1]["agent_cmd"])  # same author command in both arms

    def test_template_names_no_model(self):
        text = (BENCH_ROOT / "harness" / "arms.pilot.json").read_text(encoding="utf-8").lower()
        for family in ("opus", "sonnet", "haiku", "fable", "gpt", "gemini", "claude-opus", "claude-sonnet"):
            self.assertNotIn(family, text, family)

    def test_render_fills_every_placeholder(self):
        rendered = render_arms.render(self.template(), self.local())
        text = json.dumps(rendered)
        self.assertNotIn("{{", text)
        self.assertIn("--model author-model-x", rendered[0]["agent_cmd"])
        self.assertIn("/opt/bench/harness/setup_verifystack.py", rendered[1]["setup_cmd"])
        self.assertIn("--verifystack-dir /opt/verifystack", rendered[1]["setup_cmd"])

    def test_render_refuses_gaps_placeholders_and_unsafe_values(self):
        local = self.local()
        for mutate in (
            lambda d: d.pop("MODEL_AUTHOR"),
            lambda d: d.update(MODEL_AUTHOR="<fill in: model>"),
            lambda d: d.update(MODEL_AUTHOR="a; rm -rf /"),
            lambda d: d.update(EXTRA="1"),
            lambda d: d.update(VERIFYSTACK_DIR="/path with space"),
        ):
            bad = dict(local)
            mutate(bad)
            with self.assertRaises(ValueError):
                render_arms.render(self.template(), bad)

    def test_example_local_config_is_unfilled(self):
        example = json.loads((BENCH_ROOT / "harness" / "pilot.local.example.json").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            render_arms.render(self.template(), example)

    def test_rendered_arms_pass_the_runner_validation_when_the_kit_is_present(self):
        module = find_run_replay()
        if module is None:
            self.skipTest("run_replay.py not found (set VERIFYSTACK_DIR)")
        arms = module.validate_arms(render_arms.render(self.template(), self.local()))
        self.assertEqual([a["name"] for a in arms], ["A0", "A2"])

    def test_example_judge_config_loads_and_renders(self):
        cfg = pairwise.load_judge_config(BENCH_ROOT / "harness" / "judge" / "judge.config.example.json")
        cmd = pairwise.render_command(cfg["judge_cmd"], "judge-model", load_schema(), BENCH_ROOT / "x.json")
        self.assertIn("--model judge-model", cmd)
        self.assertIn("--json-schema", cmd)
        self.assertNotIn("$schema", cmd)

    def test_index_results_key(self):
        index = index_results([record("A0", "T1", 1, True)])
        self.assertIn(("A0", "T1", 1), index)


if __name__ == "__main__":
    unittest.main()
