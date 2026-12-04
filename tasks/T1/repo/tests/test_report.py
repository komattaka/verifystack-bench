import json
import os
import tempfile
import unittest

from nightly.report import read_report, write_report


class ReportFileTest(unittest.TestCase):
    def test_round_trip(self):
        report = {"batch_id": "nightly-1", "status": "unknown", "jobs": []}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "report.json")
            write_report(path, report)
            self.assertEqual(read_report(path), report)

    def test_creates_parent_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a", "b", "report.json")
            write_report(path, {"status": "success"})
            self.assertTrue(os.path.exists(path))

    def test_overwrites_existing_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "report.json")
            write_report(path, {"status": "success"})
            write_report(path, {"status": "failed"})
            self.assertEqual(read_report(path)["status"], "failed")

    def test_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_report(os.path.join(tmp, "report.json"), {"status": "success"})
            self.assertEqual(os.listdir(tmp), ["report.json"])

    def test_output_is_valid_json_with_trailing_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "report.json")
            write_report(path, {"b": 1, "a": 2})
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertTrue(text.endswith("\n"))
            self.assertEqual(json.loads(text), {"a": 2, "b": 1})


if __name__ == "__main__":
    unittest.main()
