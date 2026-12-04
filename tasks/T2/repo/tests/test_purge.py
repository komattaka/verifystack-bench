import unittest

from retention import Policy, purge_candidates

from .helpers import NOW, item

P = Policy(max_age_days=30, grace_days=3)


class PurgeCandidatesTest(unittest.TestCase):
    def test_empty_input(self):
        self.assertEqual(purge_candidates([], NOW, P), [])

    def test_grace_items_are_kept(self):
        items = [item("a", days=31), item("b", days=32)]
        self.assertEqual(purge_candidates(items, NOW, P), [])

    def test_expired_items_are_candidates(self):
        items = [item("a", days=5), item("b", days=34), item("c", days=200)]
        self.assertEqual([i.id for i in purge_candidates(items, NOW, P)], ["b", "c"])

    def test_preserves_input_order(self):
        items = [item("z", days=99), item("a", days=1), item("m", days=50)]
        self.assertEqual([i.id for i in purge_candidates(items, NOW, P)], ["z", "m"])

    def test_without_grace_period(self):
        items = [item("a", days=29), item("b", days=31)]
        self.assertEqual([i.id for i in purge_candidates(items, NOW, Policy(30))], ["b"])

    def test_future_items_are_never_candidates(self):
        items = [item("a", days=-10)]
        self.assertEqual(purge_candidates(items, NOW, P), [])


if __name__ == "__main__":
    unittest.main()
