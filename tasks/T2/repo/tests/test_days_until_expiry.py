import unittest

from retention import Policy, days_until_expiry

from .helpers import NOW, ago

P = Policy(max_age_days=30, grace_days=3)


class DaysUntilExpiryTest(unittest.TestCase):
    def test_new_record_has_the_full_period(self):
        self.assertEqual(days_until_expiry(NOW, NOW, P), 33)

    def test_after_max_age_only_grace_is_left(self):
        self.assertEqual(days_until_expiry(ago(days=30), NOW, P), 3)

    def test_partial_days_round_up(self):
        self.assertEqual(days_until_expiry(ago(days=1, hours=1), NOW, P), 32)

    def test_expired_record_has_zero(self):
        self.assertEqual(days_until_expiry(ago(days=40), NOW, P), 0)

    def test_never_negative(self):
        self.assertEqual(days_until_expiry(ago(days=4000), NOW, P), 0)

    def test_without_grace(self):
        self.assertEqual(days_until_expiry(ago(days=10), NOW, Policy(30)), 20)

    def test_future_record(self):
        self.assertEqual(days_until_expiry(ago(days=-2), NOW, P), 35)


if __name__ == "__main__":
    unittest.main()
