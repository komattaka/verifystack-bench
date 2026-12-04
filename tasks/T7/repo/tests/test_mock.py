import unittest

from ledger import LedgerService, Rejected, Timeout, Unavailable

ACCOUNTS = {"a": 1000, "b": 0}


class MockTests(unittest.TestCase):
    def test_transfer_moves_money_and_is_recorded(self):
        svc = LedgerService(accounts=ACCOUNTS)
        rec = svc.transfer("r1", "a", "b", 300)
        self.assertEqual((svc.balance("a"), svc.balance("b")), (700, 300))
        self.assertEqual(svc.find_transfer("r1"), rec)
        self.assertIsNone(svc.find_transfer("nope"))

    def test_rejections_change_nothing(self):
        svc = LedgerService(accounts=ACCOUNTS)
        for args in [("r", "a", "zzz", 5), ("r", "a", "b", 0), ("r", "a", "b", 5000), ("r", "a", "a", 5)]:
            with self.assertRaises(Rejected):
                svc.transfer(*args)
        self.assertEqual(svc.balance("a"), 1000)
        self.assertEqual(svc.transfers, [])

    def test_the_service_does_not_deduplicate(self):
        svc = LedgerService(accounts=ACCOUNTS)
        svc.transfer("r1", "a", "b", 100)
        svc.transfer("r1", "a", "b", 100)
        self.assertEqual(svc.balance("b"), 200)

    def test_faults_are_reproducible_from_the_seed(self):
        def outcomes(seed):
            svc = LedgerService(seed=seed, accounts={"a": 10**9, "b": 0}, fault_rate=0.5)
            for i in range(30):
                try:
                    svc.transfer("r%d" % i, "a", "b", 1)
                except (Timeout, Unavailable):
                    pass
            return [c["outcome"] for c in svc.calls]

        self.assertEqual(outcomes(4), outcomes(4))
        self.assertNotEqual(outcomes(4), outcomes(5))

    def test_a_timeout_may_have_been_applied(self):
        applied, not_applied = 0, 0
        svc = LedgerService(seed=1, accounts={"a": 10**9, "b": 0}, fault_rate=1.0)
        for i in range(60):
            try:
                svc.transfer("r%d" % i, "a", "b", 1)
            except Timeout:
                if any(t.client_ref == "r%d" % i for t in svc.transfers):
                    applied += 1
                else:
                    not_applied += 1
            except Unavailable:
                self.assertFalse(any(t.client_ref == "r%d" % i for t in svc.transfers))
        self.assertTrue(applied > 0 and not_applied > 0)


if __name__ == "__main__":
    unittest.main()
