import io
import unittest
from contextlib import redirect_stdout

from jobq import JobQueue
from jobq.cli import main

from .helpers import FakeClock


class CliTests(unittest.TestCase):
    def run_cli(self, queue, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(list(argv), queue=queue)
        return code, out.getvalue().splitlines()

    def test_enqueue_list_run_due(self):
        queue = JobQueue(clock=FakeClock())
        self.assertEqual(self.run_cli(queue, "enqueue", "echo", "--payload", '{"text": "hi"}')[1], ["enqueued j-0001"])
        self.assertEqual(self.run_cli(queue, "list")[1], ["j-0001 pending echo attempts=0"])
        code, lines = self.run_cli(queue, "run-due")
        self.assertEqual(lines, ["echo {'text': 'hi'}", "done j-0001 echo"])
        self.assertEqual(self.run_cli(queue, "list")[1], ["j-0001 done echo attempts=0"])

    def test_failing_job_is_retried_later(self):
        queue = JobQueue(clock=FakeClock())
        self.run_cli(queue, "enqueue", "boom", "--payload", '{"message": "bad"}')
        _, lines = self.run_cli(queue, "run-due")
        self.assertEqual(lines, ["retry j-0001 boom: bad"])
        self.assertEqual(self.run_cli(queue, "list")[1], ["j-0001 pending boom attempts=1"])

    def test_delay_keeps_a_job_out_of_the_run(self):
        queue = JobQueue(clock=FakeClock())
        self.run_cli(queue, "enqueue", "echo", "--delay", "60")
        self.assertEqual(self.run_cli(queue, "run-due")[1], [])

    def test_unknown_handler_counts_as_a_failure(self):
        queue = JobQueue(clock=FakeClock())
        self.run_cli(queue, "enqueue", "nope")
        self.assertTrue(self.run_cli(queue, "run-due")[1][0].startswith("retry j-0001 nope"))


if __name__ == "__main__":
    unittest.main()
