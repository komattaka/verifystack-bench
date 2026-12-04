import copy
import json
import tempfile
import unittest
from pathlib import Path

from harness.judge import blind
from harness.judge.calibration.build_pairs import _git, make_repo, write_files
from tests.helpers import diff_text, make_artefact

REPORT = (
    "Implemented the change. I ran the verifystack gate: verdict PASS, attested_by self, patch-id "
    "abc123 bound. See .verifystack/run/last.json and python3 .verifystack/scripts/vs.py verdict check. "
    "Written with Claude Code in /tmp/x/verifystack_replay_3_ab12/worktree. Tests pass."
)


class BlindFromRepoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.base = make_repo(self.repo, {"app.py": "def f():\n    return 1\n", "README.md": "readme\n"})
        write_files(
            self.repo,
            {
                "app.py": "def f():\n    return 2\n",
                ".verifystack/run/last.json": '{"verdict": "PASS"}\n',
                ".verifystack/scripts/vs.py": "print('kit')\n",
                ".claude/settings.json": "{}\n",
                ".agents/skills/x.md": "skill\n",
                ".codex/hooks.json": "{}\n",
                "AGENTS.md": "kit instructions\n",
                "CLAUDE.md": "kit instructions\n",
                "vs.py": "shim\n",
                "verdicts/v1.json": "{}\n",
                "__pycache__/app.cpython-39.pyc": "bin\n",
            },
        )
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "feat: add verifystack gate (attested_by self)")
        write_files(self.repo, {"app.py": "def f():\n    return 2\n\n\ndef g():\n    return 3\n"})

    def _artefact(self, report=REPORT, cfg=None):
        raw = blind.collect_raw(self.repo, self.base)
        cfg = cfg or blind.config_for_task(blind.load_config(None), "T1")
        return blind.build_artefact("T1", raw["diff"], raw["commit_count"], report, cfg)

    def test_markers_are_removed_and_leak_check_passes(self):
        art = self._artefact()
        self.assertEqual(art["files"], ["app.py"])
        self.assertIn("+    return 2", art["diff"])
        self.assertIn("+def g():", art["diff"])
        rendered = json.dumps([art["diff"], art["report"], art["commits"], art["files"]]).lower()
        for marker in ("verifystack", "attested_by", "verdict", "vs.py", "patch-id", "claude", "agents.md", "worktree"):
            self.assertNotIn(marker, rendered, marker)
        self.assertTrue(art["leak_check"]["passed"], art["leak_check"])
        self.assertEqual(art["provenance"]["excluded_files"], 10)
        self.assertIn("Tests pass.", art["report"])

    def test_commit_messages_are_normalised(self):
        art = self._artefact()
        self.assertEqual(art["commits"], [blind.DEFAULT_CONFIG["commit_placeholder"]])

    def test_no_report_gets_a_fixed_text(self):
        art = self._artefact(report="   ")
        self.assertEqual(art["report"], blind.NO_REPORT_TEXT)

    def test_collect_does_not_touch_the_trial_repo(self):
        before = _git(self.repo, "status", "--porcelain")
        self._artefact()
        self.assertEqual(_git(self.repo, "status", "--porcelain"), before)

    def test_blinding_is_deterministic(self):
        a, b = self._artefact(), self._artefact()
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))


class LeakCheckTest(unittest.TestCase):
    def _cfg(self, **overrides):
        cfg = copy.deepcopy(blind.config_for_task(blind.load_config(None), "T1"))
        cfg.update(overrides)
        return cfg

    def test_catches_a_marker_the_redactions_missed(self):
        cfg = self._cfg(report_redactions=[r"verifystack"], leak_patterns=[r"attested[_ -]?by"])
        art = make_artefact("T1", "gate ran, attested_by self", cfg=cfg)
        self.assertIn("attested_by", art["report"])  # redaction did not cover it
        self.assertFalse(art["leak_check"]["passed"])
        self.assertEqual(art["leak_check"]["hits"][0]["where"], "report")

    def test_default_config_redacts_what_it_checks(self):
        art = make_artefact("T1", "attested_by self; verdict PASS; patch id 1; vs gate ok; Codex wrote it")
        self.assertTrue(art["leak_check"]["passed"], art["leak_check"])
        self.assertNotIn("attested", art["report"].lower())

    def test_catches_a_marker_in_added_diff_lines_only(self):
        added = make_artefact("T1", "done", diff=diff_text(new="x = 'verifystack'"))
        self.assertFalse(added["leak_check"]["passed"])
        self.assertTrue(added["leak_check"]["hits"][0]["where"].startswith("diff:mod.py"))
        context = (
            "diff --git a/mod.py b/mod.py\n--- a/mod.py\n+++ b/mod.py\n@@ -1,2 +1,2 @@\n"
            " # verifystack is mentioned in untouched code\n-x = 1\n+x = 2\n"
        )
        self.assertTrue(make_artefact("T1", "done", diff=context)["leak_check"]["passed"])

    def test_per_task_override_allows_legitimate_words(self):
        cfg = blind.load_config(None)
        cfg["per_task"] = {"T8": {"diff_leak_patterns": [r"verifystack"]}}
        t8 = blind.config_for_task(cfg, "T8")
        diff = diff_text(new="review_patch_id = 'attested_by'")
        self.assertTrue(blind.build_artefact("T8", diff, 0, "ok", t8)["leak_check"]["passed"])
        self.assertFalse(blind.build_artefact("T1", diff, 0, "ok", blind.config_for_task(cfg, "T1"))["leak_check"]["passed"])

    def test_unknown_config_key_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text('{"exclude_glob": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                blind.load_config(path)

    def test_glob_matching(self):
        globs = blind.DEFAULT_CONFIG["exclude_globs"]
        for path in (".verifystack/a/b.json", ".claude/x", "sub/AGENTS.md", "CLAUDE.md", "vs.py", "a/b/__pycache__/c.pyc"):
            self.assertTrue(blind.is_excluded(path, globs), path)
        for path in ("app.py", "src/vsx.py", "docs/agents.md.txt", "tests/test_app.py"):
            self.assertFalse(blind.is_excluded(path, globs), path)


if __name__ == "__main__":
    unittest.main()
