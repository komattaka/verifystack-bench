import unittest

from harness.judge.calibration import check_reuse
from harness.judge.common import DEFAULT_RUBRIC_PATH


class CheckReuseTest(unittest.TestCase):
    def previous(self, rubric, model="m"):
        return [
            {"task": k[0], "order": k[1], "prompt_sha256": v, "model": model, "error": None}
            for k, v in check_reuse.expected_prompt_hashes(rubric).items()
        ]

    def test_identical_setup_is_reusable(self):
        rubric = DEFAULT_RUBRIC_PATH.read_text(encoding="utf-8")
        self.assertEqual(check_reuse.check(self.previous(rubric), "m", rubric), [])

    def test_changed_rubric_or_model_or_missing_record_is_not(self):
        rubric = DEFAULT_RUBRIC_PATH.read_text(encoding="utf-8")
        self.assertTrue(check_reuse.check(self.previous(rubric + "\nextra"), "m", rubric))
        self.assertTrue(check_reuse.check(self.previous(rubric), "other", rubric))
        self.assertTrue(check_reuse.check(self.previous(rubric)[:-1], "m", rubric))


if __name__ == "__main__":
    unittest.main()
