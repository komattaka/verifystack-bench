import json
import os
import subprocess
import sys
import tempfile
import unittest

TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "review_record.py")


def git(cwd, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    res = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                         cwd=cwd, env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return res.stdout


def tool(cwd, *args):
    return subprocess.run([sys.executable, "-B", TOOL, *args], cwd=cwd, capture_output=True, text=True)


class ReviewRecordTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = self._tmp.name
        git(self.repo, "init", "-q", "-b", "main")
        with open(os.path.join(self.repo, "a.txt"), "w") as fh:
            fh.write("one\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        with open(os.path.join(self.repo, name), "w") as fh:
            fh.write(text)

    def test_nothing_to_review(self):
        self.assertEqual(tool(self.repo).returncode, 2)

    def test_record_then_check(self):
        self.write("a.txt", "one\ntwo\n")
        self.assertEqual(tool(self.repo).returncode, 0)
        with open(os.path.join(self.repo, "REVIEW.json")) as fh:
            self.assertEqual(len(json.load(fh)["patch_id"]), 40)
        self.assertEqual(tool(self.repo, "--check").returncode, 0)

    def test_new_file_changes_the_binding(self):
        self.write("a.txt", "one\ntwo\n")
        tool(self.repo)
        self.write("b.txt", "new\n")
        self.assertEqual(tool(self.repo, "--check").returncode, 1)

    def test_committing_does_not_change_the_binding(self):
        self.write("a.txt", "one\ntwo\n")
        tool(self.repo)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "work")
        self.assertEqual(tool(self.repo, "--check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
