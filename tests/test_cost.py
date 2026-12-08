import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import runner_tee, setup_verifystack as sv, verifier_usage as vu
from harness.judge import cost, score, snapshot
from harness.judge.calibration.build_pairs import make_repo, write_files
from harness.judge.common import BENCH_ROOT, write_jsonl
from tests.helpers import quiet, record


def result_json(cost_usd=0.25, turns=3, inp=100, out=50):
    obj = {"type": "result", "subtype": "success", "is_error": False, "num_turns": turns,
           "usage": {"input_tokens": inp, "output_tokens": out}}
    if cost_usd is not None:
        obj["total_cost_usd"] = cost_usd
    return json.dumps(obj)


def init_repo(path: Path) -> Path:
    make_repo(path, {"app.py": "x = 1\n"})
    return path


class ParseTest(unittest.TestCase):
    def test_fields_and_nulls(self):
        p = vu.parse_claude_result(result_json())
        self.assertEqual((p["total_cost_usd"], p["num_turns"], p["input_tokens"], p["output_tokens"]), (0.25, 3, 100, 50))
        self.assertIsNone(p["cache_read_input_tokens"])  # absent stays null
        self.assertIsNone(vu.parse_claude_result(result_json(cost_usd=None))["total_cost_usd"])
        self.assertIsNone(vu.parse_claude_result("not json")["total_cost_usd"])
        self.assertIsNone(vu.parse_claude_result('{"type": "other", "total_cost_usd": 1}')["total_cost_usd"])
        self.assertIsNone(vu.parse_claude_result('{"type": "result", "total_cost_usd": true}')["total_cost_usd"])


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = init_repo(Path(self.tmp.name) / "r")

    def run_dir(self, pid, text):
        write_files(self.repo, {f".verifystack/run/{pid}/runner.stdout": text})

    def tee_log(self, *stdouts):
        common = vu.git_common_dir(self.repo)
        with (common / vu.TEE_LOG_NAME).open("a", encoding="utf-8") as fh:
            for s in stdouts:
                fh.write(json.dumps({"exit": 0, "stdout": s}) + "\n")

    def test_no_runs_is_a_known_zero(self):
        s = vu.collect(self.repo)
        self.assertEqual((s["source"], s["invocations"], s["cost_complete"], s["total_cost_usd"]), ("none", 0, True, None))

    def test_tee_log_counts_repeated_runs_of_one_patch_id(self):
        self.tee_log(result_json(0.25), result_json(0.5, turns=2))
        self.run_dir("abc", result_json(0.5, turns=2))  # the overwritten dir holds only the last run
        s = vu.collect(self.repo)
        self.assertEqual((s["source"], s["invocations"], s["total_cost_usd"], s["num_turns"]), ("tee_log", 2, 0.75, 5))
        self.assertEqual(s["input_tokens"], 200)
        self.assertTrue(s["cost_complete"])

    def test_unreported_cost_is_incomplete_not_zero(self):
        self.tee_log(result_json(0.25), result_json(None), "")
        s = vu.collect(self.repo)
        self.assertEqual((s["invocations"], s["invocations_with_cost"], s["total_cost_usd"]), (3, 1, 0.25))
        self.assertFalse(s["cost_complete"])

    def test_all_unreported_total_is_null(self):
        self.tee_log("garbage")
        s = vu.collect(self.repo)
        self.assertIsNone(s["total_cost_usd"])
        self.assertFalse(s["cost_complete"])

    def test_run_dir_only_is_a_floor(self):
        self.run_dir("a", result_json(0.25))
        self.run_dir("b", result_json(0.25))
        s = vu.collect(self.repo)
        self.assertEqual((s["source"], s["invocations"], s["total_cost_usd"]), ("run_dir", 2, 0.5))
        self.assertFalse(s["cost_complete"])
        self.assertTrue(any("overwrite" in x for x in s["limitations"]))

    def test_more_run_dirs_than_log_lines_is_incomplete(self):
        self.tee_log(result_json(0.25))
        self.run_dir("a", result_json(0.25))
        self.run_dir("b", result_json(0.25))
        self.assertFalse(vu.collect(self.repo)["cost_complete"])

    def test_snapshot_writes_verifier_usage(self):
        base = vu.subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(self.repo), capture_output=True, text=True).stdout.strip()
        self.tee_log(result_json(0.25))
        env = dict(os.environ, BENCH_SNAPSHOT_DIR=str(Path(self.tmp.name) / "snaps"), BENCH_ARM="A2", VERIFYSTACK_TASK_ID="T1",
                   VERIFYSTACK_TRIAL="0", VERIFYSTACK_COMMIT=base, VERIFYSTACK_TRIAL_WORKTREE=str(self.repo))
        dest = snapshot.write_snapshot(env)
        got = json.loads((dest / "verifier_usage.json").read_text())
        self.assertEqual((got["invocations"], got["total_cost_usd"]), (1, 0.25))


class TeeTest(unittest.TestCase):
    def test_passthrough_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            body = result_json(0.1)
            code = f"import sys; sys.stdin.read(); sys.stdout.write({body!r}); sys.stderr.write('warn'); sys.exit(4)"
            res = subprocess.run([sys.executable, str(BENCH_ROOT / "harness" / "runner_tee.py"), "--", sys.executable, "-c", code],
                                 cwd=str(repo), input=b"brief", capture_output=True, check=False)
            self.assertEqual((res.returncode, res.stdout.decode(), res.stderr.decode()), (4, body, "warn"))
            log = (vu.git_common_dir(repo) / vu.TEE_LOG_NAME).read_text().splitlines()
            self.assertEqual(len(log), 1)
            self.assertEqual(json.loads(log[0])["stdout"], body)
            self.assertEqual(vu.collect(repo)["total_cost_usd"], 0.1)

    def test_usage_and_missing_command(self):
        self.assertEqual(quiet(runner_tee.main, []), 2)
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(init_repo(Path(tmp) / "r"))
            try:
                self.assertEqual(quiet(runner_tee.main, ["--", "/nonexistent/cmd"]), 127)
            finally:
                os.chdir(old)


class TripCapTest(unittest.TestCase):
    """Hard cumulative per-trial verifier cap in runner_tee.py (no model is ever called here)."""

    TEE = str(BENCH_ROOT / "harness" / "runner_tee.py")

    def run_tee(self, repo, command, *head, env=None):
        full = dict(os.environ, **(env or {}))
        full.pop("PER_TRIAL_VERIFIER_CAP_USD", None) if env is None else None
        return subprocess.run([sys.executable, self.TEE, *head, "--", *command], cwd=str(repo), input=b"brief",
                              capture_output=True, check=False, env=full)

    def fake_runner(self, tmp, marker):
        """A command that records its argv and the fact that it ran, standing in for `claude -p`."""
        script = Path(tmp) / "fake_claude.py"
        script.write_text(
            "import json, sys\n"
            f"open({str(marker)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "sys.stdin.read()\n"
            "print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'total_cost_usd': 0.3}))\n",
            encoding="utf-8")
        return [sys.executable, str(script), "-p", "--max-budget-usd", "0.5"]

    def test_second_call_gets_the_remaining_budget_and_third_is_not_made(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            marker = Path(tmp) / "calls.log"
            cmd = self.fake_runner(tmp, marker)
            r1 = self.run_tee(repo, cmd, "--per-trial-cap-usd", "0.5")
            r2 = self.run_tee(repo, cmd, "--per-trial-cap-usd", "0.5")  # 0.3 spent, 0.2 left
            r3 = self.run_tee(repo, cmd, "--per-trial-cap-usd", "0.5")  # 0.6 spent: nothing left
            calls = [json.loads(x) for x in marker.read_text().splitlines()]
            self.assertEqual(len(calls), 2)  # the third call never started the command
            self.assertEqual(calls[0][calls[0].index("--max-budget-usd") + 1], "0.5000")
            self.assertEqual(calls[1][calls[1].index("--max-budget-usd") + 1], "0.2000")
            self.assertEqual((r1.returncode, r2.returncode, r3.returncode), (0, 0, 0))
            out = json.loads(r3.stdout)
            self.assertEqual((out["type"], out["is_error"], out["reason"]), ("result", True, "bench_verifier_budget_exhausted"))
            log = [json.loads(x) for x in (vu.git_common_dir(repo) / vu.TEE_LOG_NAME).read_text().splitlines()]
            self.assertEqual(len(log), 3)
            self.assertEqual(log[2]["skipped"], "bench_verifier_budget_exhausted")

    def test_exhausted_result_is_an_error_the_kit_extractor_rejects(self):
        sys.path.insert(0, str(Path(os.environ.get("VERIFYSTACK_DIR") or BENCH_ROOT.parent / "verifystack") / "scripts"))
        try:
            from verifystack import runner as vs_runner
        except ImportError:
            self.skipTest("verifystack checkout not available")
        finally:
            sys.path.pop(0)
        ext = vs_runner.extract("claude-json", 0, runner_tee.exhausted_result(0.6, 0.5), b"", None)
        self.assertIsNone(ext.findings_raw)
        self.assertEqual(ext.outcome, "error")

    def test_unknown_cost_counts_at_the_per_review_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            common = vu.git_common_dir(repo)
            (common / vu.TEE_LOG_NAME).write_text(json.dumps({"exit": 1, "stdout": "garbage"}) + "\n", encoding="utf-8")
            marker = Path(tmp) / "calls.log"
            res = self.run_tee(repo, self.fake_runner(tmp, marker), "--per-trial-cap-usd", "0.5")  # 0.5 assumed: exhausted
            self.assertFalse(marker.exists())
            self.assertEqual(json.loads(res.stdout)["reason"], "bench_verifier_budget_exhausted")

    def test_cap_comes_from_the_environment_and_defaults_to_half_a_dollar(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            marker = Path(tmp) / "calls.log"
            cmd = self.fake_runner(tmp, marker)
            self.run_tee(repo, cmd, env={"PER_TRIAL_VERIFIER_CAP_USD": "0.35"})
            self.run_tee(repo, cmd, env={"PER_TRIAL_VERIFIER_CAP_USD": "0.35"})  # 0.3 spent, 0.05 left
            calls = [json.loads(x) for x in marker.read_text().splitlines()]
            self.assertEqual(calls[1][calls[1].index("--max-budget-usd") + 1], "0.0500")
        self.assertEqual(runner_tee._positive(None, 0.5), 0.5)
        self.assertEqual(runner_tee._positive("-1", 0.5), 0.5)

    def test_setup_bakes_the_trial_cap_into_the_runner(self):
        runner = {"tool": "claude-code", "argv": ["claude", "-p"], "extract": "claude-json"}
        argv = sv.bound_runner(runner, "0.5", per_trial_cap_usd="0.4")["argv"]
        self.assertEqual(argv[2:5], ["--per-trial-cap-usd", "0.4", "--"])
        arms = json.loads((BENCH_ROOT / "harness" / "arms.pilot.json").read_text())
        a2 = next(a for a in arms if a["name"] == "A2")
        self.assertIn("--per-trial-verifier-cap-usd {{PER_TRIAL_VERIFIER_CAP_USD}}", a2["setup_cmd"])
        example = json.loads((BENCH_ROOT / "harness" / "pilot.local.example.json").read_text())
        self.assertEqual(example["PER_TRIAL_VERIFIER_CAP_USD"], "0.5")


class BoundRunnerTest(unittest.TestCase):
    RUNNER = {"tool": "claude-code", "argv": ["claude", "-p", "--model", "{model}", "--no-session-persistence"], "extract": "claude-json"}

    def test_cap_and_tee_added(self):
        out = sv.bound_runner(self.RUNNER, "0.5")
        argv = out["argv"]
        self.assertEqual(argv[1], str(sv.TEE_SCRIPT))
        self.assertEqual(argv[2:4], ["--", "claude"])
        self.assertEqual(argv[-2:], ["--max-budget-usd", "0.5"])
        self.assertEqual(self.RUNNER["argv"][0], "claude")  # input is not mutated

    def test_existing_cap_is_replaced(self):
        runner = dict(self.RUNNER, argv=self.RUNNER["argv"] + ["--max-budget-usd", "9"])
        argv = sv.bound_runner(runner, "0.5")["argv"]
        self.assertEqual(argv.count("--max-budget-usd"), 1)
        self.assertEqual(argv[-1], "0.5")

    def test_unknown_runner_is_refused(self):
        with self.assertRaises(sv.SetupError):
            sv.bound_runner({"argv": ["codex", "exec"]}, "0.5")

    def test_arms_template_passes_the_cap_placeholder(self):
        arms = json.loads((BENCH_ROOT / "harness" / "arms.pilot.json").read_text())
        a2 = next(a for a in arms if a["name"] == "A2")
        self.assertIn("--per-review-cap-usd {{PER_REVIEW_CAP_USD}}", a2["setup_cmd"])
        self.assertIn("PER_REVIEW_CAP_USD", json.loads((BENCH_ROOT / "harness" / "pilot.local.example.json").read_text()))


class CostSummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.snaps = Path(self.tmp.name) / "snaps"

    def snap(self, arm, task, trial, usage):
        d = self.snaps / task / arm / str(trial)
        d.mkdir(parents=True)
        (d / "verifier_usage.json").write_text(json.dumps(usage), encoding="utf-8")

    def rec(self, arm, task, trial, author):
        r = record(arm, task, trial, True)
        r["usage"] = {"total_cost_usd": author} if author is not None else None
        return r

    def test_split_columns_and_known_total(self):
        self.snap("A0", "T1", 0, {"invocations": 0, "total_cost_usd": None, "cost_complete": True})
        self.snap("A2", "T1", 0, {"invocations": 2, "total_cost_usd": 0.75, "cost_complete": True})
        rows = {r["arm"]: r for r in cost.cost_summary([self.rec("A0", "T1", 0, 1.0), self.rec("A2", "T1", 0, 1.0)], self.snaps)}
        self.assertEqual((rows["A0"]["author_usd"], rows["A0"]["verifier_usd"], rows["A0"]["total_usd"]), (1.0, 0.0, 1.0))
        self.assertEqual((rows["A2"]["verifier_usd"], rows["A2"]["verifier_invocations"], rows["A2"]["total_usd"]), (0.75, 2, 1.75))
        self.assertFalse(rows["A0"]["total_is_lower_bound"] or rows["A2"]["total_is_lower_bound"])

    def test_unknown_parts_make_a_flagged_lower_bound(self):
        self.snap("A2", "T1", 0, {"invocations": 2, "total_cost_usd": 0.25, "cost_complete": False})
        recs = [self.rec("A2", "T1", 0, 1.0), self.rec("A2", "T1", 1, 1.0), self.rec("A2", "T2", 0, None)]  # T1/1 has no snapshot
        (row,) = cost.cost_summary(recs, self.snaps)
        self.assertEqual((row["verifier_unknown_trials"], row["author_unknown_trials"]), (3, 1))
        self.assertEqual(row["total_usd"], 2.25)
        self.assertTrue(row["total_is_lower_bound"])
        self.assertIn(">= 2.2500", cost.format_markdown([row]))

    def test_score_cli_adds_costs(self):
        self.snap("A2", "T1", 0, {"invocations": 1, "total_cost_usd": 0.5, "cost_complete": True})
        results, jud, out = Path(self.tmp.name) / "r.jsonl", Path(self.tmp.name) / "j.jsonl", Path(self.tmp.name) / "s.json"
        write_jsonl(results, [self.rec("A2", "T1", 0, 1.0)])
        write_jsonl(jud, [])
        self.assertEqual(quiet(score.main, ["--results", str(results), "--judgements", str(jud), "--snapshots", str(self.snaps),
                                            "--out-summary", str(out)]), 0)
        self.assertEqual(json.loads(out.read_text())["costs"][0]["total_usd"], 1.5)


class CostCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        snap = self.tmp / "snaps" / "T1" / "A2" / "0"
        snap.mkdir(parents=True)
        (snap / "verifier_usage.json").write_text(json.dumps({"invocations": 1, "total_cost_usd": 0.5, "cost_complete": True}))
        r = record("A2", "T1", 0, True)
        r["usage"] = {"total_cost_usd": 1.0}
        write_jsonl(self.tmp / "results.jsonl", [r])
        write_jsonl(self.tmp / "j1.jsonl", [
            {"status": "ok", "cost_usd": 0.25, "cost_known": True},
            {"status": "judge_error", "cost_usd": 0.5, "cost_known": False},
            {"status": "skipped", "cost_usd": None},
        ])
        write_jsonl(self.tmp / "j2.jsonl", [{"status": "ok"}])  # old record, no cost: counted at the assumed cost

    def run_cli(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cost.main(["--trials", str(self.tmp / "results.jsonl"), str(self.tmp / "snaps"),
                              "--judgements", str(self.tmp / "j1.jsonl"), str(self.tmp / "j2.jsonl"), *extra])
        return code, json.loads(out.getvalue().splitlines()[-1])

    def test_sums_author_verifier_judge(self):
        code, summary = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual((summary["author_usd"], summary["verifier_usd"], summary["judge_usd"]), (1.0, 0.5, 1.25))
        self.assertEqual((summary["judge_calls"], summary["judge_assumed_calls"]), (3, 2))
        self.assertEqual(summary["total_usd"], 2.75)
        self.assertFalse(summary["total_is_lower_bound"])

    def test_cap_exits_3_at_or_above_and_0_below(self):
        self.assertEqual(self.run_cli("--cap-usd", "2.75")[0], 3)
        self.assertEqual(self.run_cli("--cap-usd", "2.76")[0], 0)
        code, summary = self.run_cli("--cap-usd", "1")
        self.assertEqual(code, 3)
        self.assertTrue(summary["cap_reached"])

    def test_missing_files_are_skipped_and_unknown_is_a_lower_bound(self):
        (self.tmp / "snaps" / "T1" / "A2" / "0" / "verifier_usage.json").unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cost.main(["--trials", str(self.tmp / "results.jsonl"), str(self.tmp / "snaps"),
                              "--trials", str(self.tmp / "nope.jsonl"), str(self.tmp / "nope"),
                              "--judgements", str(self.tmp / "absent.jsonl")])
        self.assertEqual(code, 0)
        summary = json.loads(out.getvalue().splitlines()[-1])
        self.assertTrue(summary["total_is_lower_bound"])
        self.assertEqual(summary["total_usd"], 1.0)


if __name__ == "__main__":
    unittest.main()


class OAuthTokenPassthroughTest(unittest.TestCase):
    """The subscription OAuth token must reach every `claude` this harness launches (no model is called)."""

    def test_runner_tee_forwards_the_token_to_the_nested_verifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_repo(Path(tmp) / "r")
            code = "import os, sys; sys.stdin.read(); sys.stdout.write(os.environ.get('CLAUDE_CODE_OAUTH_TOKEN', 'MISSING'))"
            env = dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN="tok-test")
            res = subprocess.run([sys.executable, str(BENCH_ROOT / "harness" / "runner_tee.py"), "--", sys.executable, "-c", code],
                                 cwd=str(repo), input=b"brief", capture_output=True, check=False, env=env)
            self.assertEqual(res.stdout.decode(), "tok-test")

    def test_judge_env_forwards_the_token_under_isolated_home(self):
        from harness.judge import pairwise
        cfg = pairwise.load_judge_config(BENCH_ROOT / "harness" / "judge" / "judge.config.example.json")
        old = {k: os.environ.get(k) for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")}
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "tok-test"
        os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            env = pairwise.judge_env(cfg, Path("/nonexistent/home"))
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual(env.get("CLAUDE_CODE_OAUTH_TOKEN"), "tok-test")
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertEqual(env["HOME"], "/nonexistent/home")

    def test_arms_and_judge_configs_pass_the_token(self):
        import json as _json
        for arm in _json.loads((BENCH_ROOT / "harness" / "arms.pilot.json").read_text()):
            self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", arm["env_passthrough"])
        cfg = _json.loads((BENCH_ROOT / "harness" / "judge" / "judge.config.example.json").read_text())
        self.assertEqual(cfg["env_passthrough"], ["CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"])
