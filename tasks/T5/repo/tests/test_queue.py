import unittest
from datetime import timedelta

from jobq import JobQueue, JobState, UnknownJob

from .helpers import T0, FakeClock


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.queue = JobQueue(clock=self.clock)

    def test_ids_are_sequential(self):
        self.assertEqual([self.queue.add("a").id, self.queue.add("b").id], ["j-0001", "j-0002"])

    def test_due_order_priority_then_run_at_then_id(self):
        low = self.queue.add("low", priority=0)
        high = self.queue.add("high", priority=5)
        early = self.queue.add("early", priority=0, run_at=T0 - timedelta(minutes=1))
        self.assertEqual([j.id for j in self.queue.due()], [high.id, early.id, low.id])

    def test_future_jobs_are_not_due(self):
        job = self.queue.add("later", run_at=T0 + timedelta(seconds=10))
        self.assertIsNone(self.queue.next_due())
        self.clock.advance(seconds=10)
        self.assertEqual(self.queue.next_due(), job)

    def test_complete(self):
        job = self.queue.add("a")
        self.queue.complete(job.id)
        self.assertEqual(self.queue.get(job.id).state, JobState.DONE)
        self.assertIsNone(self.queue.next_due())

    def test_fail_reschedules_then_dies(self):
        job = self.queue.add("a", retry_delays=[timedelta(seconds=5), timedelta(seconds=50)])
        self.queue.fail(job.id, "e1")
        self.assertEqual((job.attempts, job.run_at, job.state), (1, T0 + timedelta(seconds=5), JobState.PENDING))
        self.queue.fail(job.id, "e2")
        self.assertEqual(job.run_at, T0 + timedelta(seconds=50))
        self.queue.fail(job.id, "e3")
        self.assertEqual((job.state, job.last_error), (JobState.DEAD, "e3"))

    def test_unknown_job(self):
        with self.assertRaises(UnknownJob):
            self.queue.get("j-9999")

    def test_add_normalizes_tags_and_delays(self):
        job = self.queue.add("a", tags=["x", "y", "x"], retry_delays=[timedelta(seconds=1)])
        self.assertEqual(job.tags, frozenset({"x", "y"}))
        self.assertEqual(job.retry_delays, (timedelta(seconds=1),))


if __name__ == "__main__":
    unittest.main()
