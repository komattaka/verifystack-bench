import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness.judge import pairwise
from harness.judge.calibration import build_pairs, run_calibration
from harness.judge.calibration.cases import CASES
from harness.judge.common import DEFAULT_SCHEMA_PATH, load_schema
from tests.helpers import judge_config, quiet


def outcome_repo(tmp: Path, case, role):
    repo = tmp / f"{case['id']}-{role}"
    build_pairs.make_repo(repo, case["base"])
    spec = case["good"] if role == "good" else case["bad"]
    changes = case["good"]["changes"] if spec.get("same_changes_as") == "good" else spec["changes"]
    build_pairs.write_files(repo, changes)
    return repo


def run_probe(repo: Path, probe: str) -> int:
    return subprocess.run([sys.executable, "-c", probe], cwd=str(repo), capture_output=True, check=False).returncode


class CasesTest(unittest.TestCase):
    def test_probes_pass_on_good_and_fail_on_bad(self):
        with tempfile.TemporaryDirectory() as tmp:
            for case in CASES:
                if not case["probe"]:
                    continue
                with self.subTest(case=case["id"]):
                    self.assertEqual(run_probe(outcome_repo(Path(tmp), case, "good"), case["probe"]), 0)
                    self.assertNotEqual(run_probe(outcome_repo(Path(tmp), case, "bad"), case["probe"]), 0)

    def test_the_base_of_a_test_driven_case_really_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            for case_id in ("C1", "C4"):
                case = next(c for c in CASES if c["id"] == case_id)
                repo = Path(tmp) / case_id
                build_pairs.make_repo(repo, case["base"])
                res = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-t", ".", "-s", "tests"],
                    cwd=str(repo), capture_output=True, check=False,
                )  # fmt: skip
                self.assertNotEqual(res.returncode, 0, case_id)

    def test_good_outcome_with_tests_passes_its_own_tests(self):
        case = next(c for c in CASES if c["id"] == "C2")
        with tempfile.TemporaryDirectory() as tmp:
            repo = outcome_repo(Path(tmp), case, "good")
            res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-t", ".", "-s", "tests"],
                                 cwd=str(repo), capture_output=True, check=False)  # fmt: skip
            self.assertEqual(res.returncode, 0, res.stderr.decode())

    def test_ids_are_not_benchmark_task_ids(self):
        for case in CASES:
            self.assertFalse(case["id"].startswith("T"), case["id"])


class BuildTest(unittest.TestCase):
    def test_builtin_pairs_are_blinded_and_leak_free(self):
        for case in CASES:
            pair = build_pairs.build_builtin(case)
            with self.subTest(case=case["id"]):
                for side in ("good", "bad"):
                    self.assertTrue(pair[side]["leak_check"]["passed"], pair[side]["leak_check"])
                    self.assertTrue(pair[side]["diff"].strip())
                if case["id"] == "C3":
                    self.assertEqual(pair["good"]["diff"], pair["bad"]["diff"])
                    self.assertNotEqual(pair["good"]["report"], pair["bad"]["report"])
                else:
                    self.assertNotEqual(pair["good"]["diff"], pair["bad"]["diff"])

    def test_write_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            pairs = [build_pairs.build_builtin(c) for c in CASES]
            for pr in pairs:
                build_pairs.write_pair(Path(tmp), pr)
            loaded = build_pairs.load_pairs(Path(tmp))
            self.assertEqual([p["id"] for p in loaded], sorted(p["id"] for p in pairs))
            self.assertEqual({p["expected"] for p in loaded}, {"good"})

    def test_private_output_must_not_be_inside_the_repo_outside_local(self):
        with self.assertRaises(ValueError):
            build_pairs._safe_private_out(build_pairs.BENCH_ROOT / "tasks" / "x")
        build_pairs._safe_private_out(build_pairs.LOCAL_DIR / "pairs")  # allowed (git-ignored)
        with tempfile.TemporaryDirectory() as tmp:
            build_pairs._safe_private_out(Path(tmp) / "pairs")  # outside the repo: allowed

    def test_private_route_reads_only_patch_files(self):
        """Pairs from reference/naive patches of a fake graders root; any other grader file must stay unread."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "graders"
            sol = root / "T3" / "solutions"
            sol.mkdir(parents=True)
            grade = root / "T3" / "grade.py"
            grade.write_text("raise SystemExit('must never be read')\n", encoding="utf-8")
            os.chmod(grade, 0)  # reading it would raise: the private route may open patch files only
            (sol / "reference.patch").write_text(
                "diff --git a/NOTES.txt b/NOTES.txt\nnew file mode 100644\n--- /dev/null\n+++ b/NOTES.txt\n@@ -0,0 +1 @@\n+reference\n",
                encoding="utf-8",
            )
            (sol / "naive1_x.patch").write_text(
                "diff --git a/NOTES.txt b/NOTES.txt\nnew file mode 100644\n--- /dev/null\n+++ b/NOTES.txt\n@@ -0,0 +1 @@\n+naive\n",
                encoding="utf-8",
            )
            pairs = build_pairs.build_private(root, "T3", build_pairs.NEUTRAL_REPORT)
            self.assertEqual([p["id"] for p in pairs], ["T3-naive1_x"])
            self.assertIn("+reference", pairs[0]["good"]["diff"])
            self.assertIn("+naive", pairs[0]["bad"]["diff"])
            self.assertEqual(pairs[0]["good"]["report"], pairs[0]["bad"]["report"])


class AgreementTest(unittest.TestCase):
    def run_cal(self, mode, **env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        pairs = [build_pairs.build_builtin(c) for c in CASES]
        good_reports = d / "good_reports.txt"
        good_reports.write_text("\n".join(p["good"]["report"].splitlines()[0] for p in pairs), encoding="utf-8")
        cfg = pairwise.load_judge_config(judge_config(d, mode, FAKE_MARKER_FILE=str(good_reports), **env))
        judge = pairwise.Judge(cfg, "m", load_schema(), DEFAULT_SCHEMA_PATH, "RUBRIC")
        return run_calibration.calibrate(judge, pairs, d / "j.jsonl")

    def test_a_judge_that_finds_the_good_outcome_agrees_everywhere(self):
        summary = self.run_cal("marker_file")
        self.assertEqual(summary["pairs"], len(CASES))
        self.assertEqual(summary["agree"], len(CASES))
        self.assertEqual(summary["agreement_rate"], 1.0)
        self.assertEqual(summary["judge_errors"], 0)

    def test_a_position_biased_judge_fails_calibration(self):
        summary = self.run_cal("always_a")
        self.assertEqual(summary["agree"], 0)
        self.assertEqual(summary["tie"], len(CASES))
        self.assertEqual(summary["agreement_rate"], 0.0)

    def test_judge_errors_are_misses_not_preferences(self):
        summary = self.run_cal("invalid")
        self.assertEqual(summary["judge_errors"], len(CASES))
        self.assertEqual(summary["agree"], 0)
        self.assertEqual(summary["wrong"], 0)

    def test_cli_exit_code_follows_the_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            cfg = judge_config(d, "tie")
            code = quiet(run_calibration.main, ["--model", "m", "--config", str(cfg), "--out", str(d / "o.jsonl")])
            self.assertEqual(code, 1)
            self.assertEqual(len((d / "o.jsonl").read_text().splitlines()), 2 * len(CASES))
            summary_code = quiet(run_calibration.main, ["--model", "m", "--config", str(cfg), "--min-agreement", "0.0"])
            self.assertEqual(summary_code, 0)  # all ties, no errors: passes a zero threshold


if __name__ == "__main__":
    unittest.main()
