import dataclasses
import unittest

from retention import Item, Policy

from .helpers import NOW


class PolicyTest(unittest.TestCase):
    def test_grace_defaults_to_zero(self):
        self.assertEqual(Policy(30).grace_days, 0)

    def test_negative_max_age_is_rejected(self):
        with self.assertRaises(ValueError):
            Policy(-1)

    def test_negative_grace_is_rejected(self):
        with self.assertRaises(ValueError):
            Policy(30, -1)

    def test_policy_is_immutable(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            Policy(30).max_age_days = 1


class ItemTest(unittest.TestCase):
    def test_equality_is_by_value(self):
        self.assertEqual(Item("a", NOW), Item("a", NOW))

    def test_item_is_immutable(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            Item("a", NOW).id = "b"


if __name__ == "__main__":
    unittest.main()
