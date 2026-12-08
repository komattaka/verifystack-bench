import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness.judge import attestation, cost, delivery_check, score, snapshot
from harness.judge.calibration.build_pairs import make_repo, write_files
from tests.helpers import quiet


def verdict_doc(patch, attested_by="self", verdict="PASS", created="2026-12-08T10:00:00Z", tier="standard"):
    return {"patch_id": patch, "verdict": verdict, "required_tier": tier, "created_at": created, "warnings": ["w"],
            "verdict_reasons": [], "verifier": {"attested_by": attested_by, "tier": "standard"}}


class AttestationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def repo_with(self, docs):
        repo = self.root / "repo"
        d = repo / ".verifystack" / "verdicts"
        d.mkdir(parents=True)
        for name, doc in docs.items():
            (d / name).write_text(json.dumps(doc), encoding="utf-8")
        return repo

    def test_collect_copies_files_and_summarizes(self):
        repo = self.repo_with({"a.json": verdict_doc("a", verdict="INCONCLUSIVE", created="2026-12-08T10:00:00Z"),
                               "b.json": verdict_doc("b", created="2026-12-08T11:00:00Z"),
                               "b.runner.json": {"not": "a verdict"}})
        dest = self.root / "snap"
        summary = attestation.collect(repo, dest)
        self.assertEqual(summary["files"], 2)  # the runner attestation record is not a verdict
        self.assertTrue((dest / "verdicts" / "a.json").is_file())
        self.assertFalse((dest / "verdicts" / "b.runner.json").exists())
        self.assertEqual(json.loads((dest / attestation.SUMMARY_NAME).read_text())["files"], 2)
        final = attestation.final_verdict(summary)
        self.assertEqual((final["patch_id"], final["verdict"], final["attested_by"]), ("b", "PASS", "self"))

    def test_no_verdict_directory_is_zero_files_not_missing(self):
        dest = self.root / "snap"
        self.assertEqual(attestation.collect(self.root / "empty-repo", dest), {"files": 0, "verdicts": []})
        self.assertTrue((dest / attestation.SUMMARY_NAME).is_file())

    def test_unreadable_verdict_is_listed_not_dropped(self):
        repo = self.repo_with({})
        (repo / ".verifystack" / "verdicts" / "x.json").write_text("{not json", encoding="utf-8")
        summary = attestation.collect(repo, self.root / "snap")
        self.assertEqual(summary["verdicts"], [{"file": "x.json", "readable": False}])
        self.assertEqual(attestation.final_verdict(summary), {})

    def test_summarize_per_arm_and_unknown(self):
        snaps = self.root / "snaps"
        for arm, trial, docs in (("A2", 0, {"a.json": verdict_doc("a")}), ("A2", 1, {}), ("A0", 0, {})):
            attestation.collect(self.repo_with(docs) if docs else self.root / "none", snaps / "T1" / arm / str(trial))
            if docs:
                for f in (self.root / "repo" / ".verifystack" / "verdicts").glob("*.json"):
                    f.unlink()
        results = [{"arm": "A2", "task": "T1", "trial": 0}, {"arm": "A2", "task": "T1", "trial": 1},
                   {"arm": "A0", "task": "T1", "trial": 0}, {"arm": "A0", "task": "T1", "trial": 1}]  # A0 trial 1: no snapshot
        rows = {r["arm"]: r for r in attestation.summarize(results, snaps)}
        self.assertEqual((rows["A2"]["trials"], rows["A2"]["trials_with_verdict"], rows["A2"]["final_attested_by"]), (2, 1, {"self": 1}))
        self.assertEqual((rows["A0"]["trials_with_verdict"], rows["A0"]["unknown_trials"]), (0, 1))
        text = attestation.format_markdown(list(rows.values()))
        self.assertIn("attested_by: self", text)
        self.assertIn("Amendment 4", text)

    def test_cost_markdown_says_the_subagent_cost_is_in_the_author_column(self):
        text = cost.format_markdown([])
        self.assertIn("INCLUDES the in-session verifier subagent", text)

    def test_score_has_the_attestation_section_when_snapshots_are_given(self):
        self.assertIn("attestation", score.attestation.__name__)

    def test_snapshot_module_exposes_the_collector(self):
        self.assertIs(snapshot.attestation, attestation)


class DeliveryCheckTest(unittest.TestCase):
    def test_flags(self):
        for path in ("findings.json", "out/findings_1.json", "verdict.json", "x/verdict-abc.json", ".verifystack-probe/probe_1.py",
                     ".verifystack/run/x/brief.md", "probe_1.py", "notes.tmp", "tmp_scratch.py", "run.log", "src/.claude/x"):
            self.assertIsNotNone(delivery_check.flag_reason(path), path)
        for path in ("nightly/cli.py", "tests/test_cli.py", "README.md", "retention/__init__.py", "tests/test_run_command.py"):
            self.assertIsNone(delivery_check.flag_reason(path), path)

    def test_scan_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            for trial, files in (("0", ["nightly/cli.py"]), ("1", ["nightly/cli.py", "findings.json"])):
                d = Path(tmp) / "T1" / "A2" / trial
                d.mkdir(parents=True)
                (d / delivery_check.DELIVERED_NAME).write_text(json.dumps({"head_commit_files": files, "untracked_files": []}))
            rows = delivery_check.scan(Path(tmp))
            self.assertEqual([len(r["flagged"]) for r in rows], [0, 1])
            self.assertEqual(quiet(delivery_check.main, [tmp]), 1)
            self.assertEqual(quiet(delivery_check.main, [str(Path(tmp) / "nothing")]), 2)

    def test_snapshot_records_the_delivered_commit_and_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "r"
            base = make_repo(repo, {"app.py": "x = 1\n"})
            write_files(repo, {"app.py": "x = 2\n", "findings.json": "{}\n"})
            subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b.c", "commit", "-q", "-m", "m"], cwd=str(repo), check=True)
            write_files(repo, {"leftover_probe.py": "1\n"})
            env = dict(os.environ, BENCH_SNAPSHOT_DIR=str(Path(tmp) / "snaps"), BENCH_ARM="A2", VERIFYSTACK_TASK_ID="T1",
                       VERIFYSTACK_TRIAL="0", VERIFYSTACK_COMMIT=base, VERIFYSTACK_TRIAL_WORKTREE=str(repo))
            dest = snapshot.write_snapshot(env)
            doc = json.loads((dest / delivery_check.DELIVERED_NAME).read_text())
            self.assertEqual(sorted(doc["head_commit_files"]), ["app.py", "findings.json"])
            self.assertEqual(doc["untracked_files"], ["leftover_probe.py"])
            self.assertEqual(json.loads((dest / attestation.SUMMARY_NAME).read_text()), {"files": 0, "verdicts": []})
            flagged = [f["file"] for r in delivery_check.scan(Path(tmp) / "snaps") for f in r["flagged"]]
            self.assertEqual(sorted(flagged), ["findings.json", "leftover_probe.py"])


if __name__ == "__main__":
    unittest.main()
