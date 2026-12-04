import unittest

from retention import Policy, expired_items

from .helpers import NOW, item

P = Policy(max_age_days=30, grace_days=3)


class ExpiredItemsTest(unittest.TestCase):
    def test_empty_input(self):
        self.assertEqual(expired_items([], NOW, P), [])

    def test_nothing_past_max_age(self):
        items = [item("a", days=1), item("b", days=29)]
        self.assertEqual(expired_items(items, NOW, P), [])

    def test_includes_grace_and_expired(self):
        items = [item("a", days=5), item("b", days=31), item("c", days=60)]
        self.assertEqual([i.id for i in expired_items(items, NOW, P)], ["b", "c"])

    def test_preserves_input_order(self):
        items = [item("z", days=90), item("a", days=40), item("m", days=2), item("k", days=31)]
        self.assertEqual([i.id for i in expired_items(items, NOW, P)], ["z", "a", "k"])

    def test_accepts_any_iterable(self):
        items = (item("a", days=40), item("b", days=1))
        self.assertEqual([i.id for i in expired_items(iter(items), NOW, P)], ["a"])

    def test_without_grace_matches_expired(self):
        items = [item("a", days=29), item("b", days=31)]
        self.assertEqual([i.id for i in expired_items(items, NOW, Policy(30))], ["b"])


if __name__ == "__main__":
    unittest.main()
