import unittest

from retention import ACTIVE, EXPIRED, GRACE, Policy, summarize

from .helpers import NOW, item

P = Policy(max_age_days=30, grace_days=3)


class SummarizeTest(unittest.TestCase):
    def test_empty_input_has_all_keys(self):
        self.assertEqual(summarize([], NOW, P), {ACTIVE: 0, GRACE: 0, EXPIRED: 0})

    def test_counts_per_status(self):
        items = [item("a", days=1), item("b", days=2), item("c", days=31), item("d", days=90)]
        self.assertEqual(summarize(items, NOW, P), {ACTIVE: 2, GRACE: 1, EXPIRED: 1})

    def test_counts_add_up(self):
        items = [item(str(n), days=n * 7) for n in range(12)]
        self.assertEqual(sum(summarize(items, NOW, P).values()), len(items))

    def test_without_grace_there_is_no_grace_bucket_content(self):
        items = [item("a", days=29), item("b", days=31), item("c", days=100)]
        self.assertEqual(summarize(items, NOW, Policy(30)), {ACTIVE: 1, GRACE: 0, EXPIRED: 2})


if __name__ == "__main__":
    unittest.main()
