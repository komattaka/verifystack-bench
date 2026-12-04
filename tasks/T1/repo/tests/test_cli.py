import contextlib
import io
import os
import tempfile
import unittest

from nightly import config
from nightly.cli import main
from nightly.report import write_report


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class CliTest(unittest.TestCase):
    def test_jobs_lists_configured_jobs(self):
        code, out = run_cli("jobs")
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), list(config.NIGHTLY_JOBS))

    def test_show_prints_summary(self):
        report = {
            "batch_id": "nightly-7",
            "status": "failed",
            "jobs": [
                {"name": "ingest", "job_id": "job-0001", "status": "failed", "evidence_id": None,
                 "error": "exit status 1: upstream table locked"},
                {"name": "dedupe", "job_id": "job-0002", "status": "succeeded",
                 "evidence_id": "ev-0123456789", "error": None},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.json")
            write_report(path, report)
            code, out = run_cli("show", path)
        self.assertEqual(code, 0)
        self.assertIn("batch nightly-7: failed", out)
        self.assertIn("ev-0123456789", out)

    def test_unknown_command_is_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["nope"])

    def test_max_polls_is_positive(self):
        self.assertGreater(config.MAX_POLLS, 0)


if __name__ == "__main__":
    unittest.main()
