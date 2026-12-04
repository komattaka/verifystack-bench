import unittest

from slugkit import slugify


class SlugifyTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")

    def test_collapses_runs_and_strips_edges(self):
        self.assertEqual(slugify("  --Hello   --  World--  "), "hello-world")

    def test_digits_are_kept(self):
        self.assertEqual(slugify("Top 10 Tips (2026)"), "top-10-tips-2026")

    def test_custom_separator(self):
        self.assertEqual(slugify("Hello World", sep="_"), "hello_world")

    def test_separator_must_be_one_character(self):
        with self.assertRaises(ValueError):
            slugify("a b", sep="--")

    def test_empty_and_symbols_only(self):
        self.assertEqual(slugify(""), "")
        self.assertEqual(slugify("!!!"), "")

    def test_max_length_shorter_than_slug(self):
        self.assertLessEqual(len(slugify("a fairly long title here", max_length=10)), 10)

    def test_max_length_not_reached(self):
        self.assertEqual(slugify("short", max_length=50), "short")

    def test_max_length_must_be_positive(self):
        with self.assertRaises(ValueError):
            slugify("abc", max_length=0)


if __name__ == "__main__":
    unittest.main()
