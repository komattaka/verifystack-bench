import io
import os
import unittest
from contextlib import redirect_stdout

from maskit import mask_lines
from maskit.cli import main

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples", "app.log")


class MaskerTests(unittest.TestCase):
    def test_mask_lines_keeps_line_endings(self):
        self.assertEqual(list(mask_lines(["password=a1\n", "ok\n"])), ["password=***\n", "ok\n"])

    def test_cli_masks_the_sample_log(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main([SAMPLE]), 0)
        text = out.getvalue()
        for secret in ["alice@example.com", "3f9c7a1be2d84c50", "s3cr3t-pw", "4111 1111 1111 1111", "AKIAABCDEFGHIJKLMNOP"]:
            self.assertNotIn(secret, text)
        self.assertIn("user=alice", text)
        self.assertEqual(len(text.splitlines()), 5)


if __name__ == "__main__":
    unittest.main()
