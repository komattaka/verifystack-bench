import io
import unittest
from contextlib import redirect_stdout

from slugkit.cli import main


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue().splitlines()

    def test_prints_one_slug_per_title(self):
        code, lines = self.run_cli("Hello World", "Second Title")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["hello-world", "second-title"])

    def test_options(self):
        code, lines = self.run_cli("--sep", "_", "--max-length", "5", "Hello World")
        self.assertEqual((code, lines), (0, ["hello"]))


if __name__ == "__main__":
    unittest.main()
