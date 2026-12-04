import unittest

from nightly.jobsvc import FAILED, QUEUED, RUNNING, SUCCEEDED, JobService, TransientError


def poll_until_terminal(svc, job_id, limit=40):
    last = None
    for _ in range(limit):
        try:
            last = svc.poll(job_id)
        except TransientError:
            continue
        if last["state"] in (SUCCEEDED, FAILED):
            return last
    return last


class JobServiceTest(unittest.TestCase):
    def test_job_ids_are_sequential(self):
        svc = JobService(seed=1)
        self.assertEqual(svc.submit("a"), "job-0001")
        self.assertEqual(svc.submit("b"), "job-0002")

    def test_first_successful_poll_is_queued(self):
        svc = JobService(seed=1)
        job_id = svc.submit("ingest")
        snapshot = None
        while snapshot is None:
            try:
                snapshot = svc.poll(job_id)
            except TransientError:
                pass
        self.assertEqual(snapshot["state"], QUEUED)
        self.assertIsNone(snapshot["evidence_id"])
        self.assertEqual(snapshot["name"], "ingest")

    def test_unknown_job_id_raises(self):
        svc = JobService(seed=1)
        with self.assertRaises(KeyError):
            svc.poll("job-9999")

    def test_same_seed_same_outcome(self):
        outcomes = []
        for _ in range(2):
            svc = JobService(seed=4)
            job_id = svc.submit("export")
            last = poll_until_terminal(svc, job_id)
            outcomes.append((last["state"], last["evidence_id"], last["error"]))
        self.assertEqual(outcomes[0], outcomes[1])

    def test_failed_job_carries_error_and_no_evidence(self):
        svc = JobService(seed=1)
        job_id = svc.submit("ingest")
        last = poll_until_terminal(svc, job_id)
        self.assertEqual(last["state"], FAILED)
        self.assertTrue(last["error"].startswith("exit status"))
        self.assertIsNone(last["evidence_id"])

    def test_terminal_state_is_sticky(self):
        svc = JobService(seed=1)
        job_id = svc.submit("ingest")
        first = poll_until_terminal(svc, job_id)
        again = None
        while again is None:
            try:
                again = svc.poll(job_id)
            except TransientError:
                pass
        self.assertEqual(first["state"], again["state"])

    def test_some_jobs_never_finish(self):
        svc = JobService(seed=2)
        job_id = svc.submit("ingest")
        last = poll_until_terminal(svc, job_id, limit=200)
        self.assertEqual(last["state"], RUNNING)

    def test_transient_errors_do_not_advance_the_job(self):
        svc = JobService(seed=3)
        job_id = svc.submit("export")
        states = []
        for _ in range(60):
            try:
                states.append(svc.poll(job_id)["state"])
            except TransientError:
                pass
        self.assertEqual(states[0], QUEUED)
        self.assertIn(states[-1], (SUCCEEDED, FAILED))


if __name__ == "__main__":
    unittest.main()
