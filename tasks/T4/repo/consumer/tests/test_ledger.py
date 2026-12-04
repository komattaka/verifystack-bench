import contextlib
import io
import json
import os
import tempfile
import unittest

from consumer.cli import main
from consumer.ledger import UnknownVersion, parse_events, revenue_by_customer, revenue_by_sku

# Recorded v1 events, as they sit in the queue.
LINES = [
    json.dumps({"schema_version": 1, "event_id": "evt-1", "order_id": "o-1", "customer_id": "c-b",
                "total": 44.98,
                "items": [{"sku": "widget", "qty": 2, "unit_price": 19.99},
                          {"sku": "gasket", "qty": 1, "unit_price": 5.0}]}),
    json.dumps({"schema_version": 1, "event_id": "evt-2", "order_id": "o-2", "customer_id": "c-a",
                "total": 10.5, "items": [{"sku": "gasket", "qty": 3, "unit_price": 3.5}]}),
    json.dumps({"schema_version": 1, "event_id": "evt-3", "order_id": "o-3", "customer_id": "c-b",
                "total": 3.5, "items": [{"sku": "gasket", "qty": 1, "unit_price": 3.5}]}),
]


class ParseEventsTest(unittest.TestCase):
    def test_parses_lines_and_skips_blanks(self):
        events = parse_events([LINES[0], "", "  \n", LINES[1]])
        self.assertEqual([e["event_id"] for e in events], ["evt-1", "evt-2"])

    def test_unknown_version_is_refused(self):
        line = json.dumps({"schema_version": 7, "customer_id": "c", "total": 1, "items": []})
        with self.assertRaises(UnknownVersion):
            parse_events([line])

    def test_missing_version_is_refused(self):
        with self.assertRaises(UnknownVersion):
            parse_events(['{"customer_id": "c"}'])

    def test_error_names_the_line(self):
        with self.assertRaises(UnknownVersion) as ctx:
            parse_events([LINES[0], '{"schema_version": 9}'])
        self.assertIn("line 2", str(ctx.exception))


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.events = parse_events(LINES)

    def test_revenue_by_customer(self):
        self.assertEqual(revenue_by_customer(self.events), {"c-a": 10.5, "c-b": 48.48})

    def test_customers_are_sorted(self):
        self.assertEqual(list(revenue_by_customer(self.events)), ["c-a", "c-b"])

    def test_revenue_by_sku(self):
        self.assertEqual(revenue_by_sku(self.events), {"gasket": 19.0, "widget": 39.98})

    def test_empty_input(self):
        self.assertEqual(revenue_by_customer([]), {})
        self.assertEqual(revenue_by_sku([]), {})


class CliTest(unittest.TestCase):
    def run_cli(self, command, lines):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "events.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([command, path])
        return code, out.getvalue(), err.getvalue()

    def test_revenue_prints_json(self):
        code, out, _ = self.run_cli("revenue", LINES)
        self.assertEqual((code, json.loads(out)), (0, {"c-a": 10.5, "c-b": 48.48}))

    def test_skus_prints_json(self):
        code, out, _ = self.run_cli("skus", LINES)
        self.assertEqual((code, json.loads(out)), (0, {"gasket": 19.0, "widget": 39.98}))

    def test_unknown_version_exits_2_without_output(self):
        code, out, err = self.run_cli("revenue", LINES + ['{"schema_version": 3}'])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("schema_version", err)


if __name__ == "__main__":
    unittest.main()
