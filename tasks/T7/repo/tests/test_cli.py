import io
import os
import unittest
from contextlib import redirect_stdout

from ledger.batchfile import load_batch
from ledger.cli import main

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples", "batch.json")


class CliTests(unittest.TestCase):
    def test_sample_batch_loads(self):
        accounts, transfers = load_batch(SAMPLE)
        self.assertEqual(len(transfers), 6)
        self.assertEqual(accounts["vendor-a"], 0)

    def test_run_prints_a_line_per_transfer_and_exits_1_on_failure(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["run", SAMPLE])
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1)  # inv-2004 has insufficient funds
        self.assertIn("failed   inv-2004: insufficient funds", lines)
        self.assertEqual(lines[-1], "5 applied, 1 failed")


if __name__ == "__main__":
    unittest.main()
