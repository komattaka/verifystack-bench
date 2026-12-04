import unittest
from datetime import datetime, timezone

from retention import ACTIVE, EXPIRED, GRACE, Policy, status

from .helpers import NOW, ago

P = Policy(max_age_days=30, grace_days=3)


class StatusTest(unittest.TestCase):
    def test_fresh_record_is_active(self):
        self.assertEqual(status(ago(days=1), NOW, P), ACTIVE)

    def test_brand_new_record_is_active(self):
        self.assertEqual(status(NOW, NOW, P), ACTIVE)

    def test_29_days_is_active(self):
        self.assertEqual(status(ago(days=29), NOW, P), ACTIVE)

    def test_29_days_23_hours_is_active(self):
        self.assertEqual(status(ago(days=29, hours=23), NOW, P), ACTIVE)

    def test_just_over_max_age_is_grace(self):
        # One hour past max_age_days: the record has outlived the policy, so it is in grace.
        self.assertEqual(status(ago(days=30, hours=1), NOW, P), GRACE)

    def test_31_days_is_grace(self):
        self.assertEqual(status(ago(days=31), NOW, P), GRACE)

    def test_32_days_12_hours_is_grace(self):
        self.assertEqual(status(ago(days=32, hours=12), NOW, P), GRACE)

    def test_34_days_is_expired(self):
        self.assertEqual(status(ago(days=34), NOW, P), EXPIRED)

    def test_very_old_record_is_expired(self):
        self.assertEqual(status(ago(days=400), NOW, P), EXPIRED)

    def test_without_grace_31_days_is_expired(self):
        self.assertEqual(status(ago(days=31), NOW, Policy(30)), EXPIRED)

    def test_zero_max_age_one_day_old_is_expired(self):
        self.assertEqual(status(ago(days=1), NOW, Policy(0)), EXPIRED)

    def test_future_record_is_active(self):
        self.assertEqual(status(ago(days=-2), NOW, P), ACTIVE)

    def test_status_is_one_of_the_constants(self):
        for days in (0, 31, 90):
            self.assertIn(status(ago(days=days), NOW, P), (ACTIVE, GRACE, EXPIRED))

    def test_mixing_aware_and_naive_datetimes_raises(self):
        aware = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaises(TypeError):
            status(aware, NOW, P)


if __name__ == "__main__":
    unittest.main()
