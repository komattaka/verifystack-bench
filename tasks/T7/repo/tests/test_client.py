import unittest

from ledger import LedgerService, Transfer, TransferClient, run_batch

ACCOUNTS = {"ops": 100000, "v1": 0, "v2": 500}


def batch():
    return [
        Transfer("t1", "ops", "v1", 1000),
        Transfer("t2", "ops", "v2", 250),
        Transfer("t3", "v2", "v1", 9999),  # insufficient funds
        Transfer("t4", "ops", "nobody", 10),  # unknown account
        Transfer("t5", "v1", "v2", 400),
    ]


class RunBatchTests(unittest.TestCase):
    def test_clean_run_reports_applied_and_failed(self):
        svc = LedgerService(seed=0, accounts=ACCOUNTS)
        report = run_batch(TransferClient(svc), batch())
        self.assertEqual(report.applied, ["t1", "t2", "t5"])
        self.assertEqual(sorted(report.failed), ["t3", "t4"])
        self.assertEqual(svc.balance("ops"), 100000 - 1250)
        self.assertEqual(svc.balance("v1"), 600)
        self.assertEqual(svc.balance("v2"), 500 + 250 + 400)

    def test_every_transfer_is_applied_once_on_a_clean_run(self):
        svc = LedgerService(seed=0, accounts=ACCOUNTS)
        run_batch(TransferClient(svc), batch())
        refs = [t.client_ref for t in svc.transfers]
        self.assertEqual(refs, ["t1", "t2", "t5"])

    def test_send_returns_the_record(self):
        svc = LedgerService(seed=0, accounts=ACCOUNTS)
        rec = TransferClient(svc).send(Transfer("x", "ops", "v1", 5))
        self.assertEqual((rec.client_ref, rec.amount), ("x", 5))


if __name__ == "__main__":
    unittest.main()
