import unittest

from retention import Policy, parse_policy


class ParsePolicyTest(unittest.TestCase):
    def test_max_age_only(self):
        self.assertEqual(parse_policy("30d"), Policy(30, 0))

    def test_with_grace(self):
        self.assertEqual(parse_policy("30d+3d"), Policy(30, 3))

    def test_whitespace_is_ignored(self):
        self.assertEqual(parse_policy("  7d + 1d "), Policy(7, 1))

    def test_zero_is_allowed(self):
        self.assertEqual(parse_policy("0d"), Policy(0, 0))

    def test_missing_unit_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_policy("30")

    def test_garbage_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_policy("soon")

    def test_negative_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_policy("-1d")

    def test_dangling_plus_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_policy("30d+")

    def test_three_terms_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_policy("30d+3d+1d")


if __name__ == "__main__":
    unittest.main()
