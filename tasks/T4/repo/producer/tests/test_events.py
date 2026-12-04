import io
import json
import unittest

from producer import SCHEMA_VERSION, build_event, emit
from schema import load_schema, validate

ORDER = {
    "order_id": "o-1",
    "customer_id": "c-1",
    "items": [
        {"sku": "widget", "qty": 2, "unit_price": 19.99},
        {"sku": "gasket", "qty": 1, "unit_price": 5.0},
    ],
}


class BuildEventTest(unittest.TestCase):
    def test_event_identity_fields(self):
        event = build_event(ORDER)
        self.assertEqual(event["event_id"], "evt-o-1")
        self.assertEqual(event["order_id"], "o-1")
        self.assertEqual(event["customer_id"], "c-1")

    def test_total_is_the_sum_of_the_items(self):
        self.assertEqual(build_event(ORDER)["total"], 44.98)

    def test_items_are_copied_in_order(self):
        items = build_event(ORDER)["items"]
        self.assertEqual([i["sku"] for i in items], ["widget", "gasket"])
        self.assertEqual(items[0], {"sku": "widget", "qty": 2, "unit_price": 19.99})

    def test_declares_the_schema_version(self):
        self.assertEqual(build_event(ORDER)["schema_version"], SCHEMA_VERSION)

    def test_event_validates_against_its_schema(self):
        event = build_event(ORDER)
        schema = load_schema("order_event", event["schema_version"])
        self.assertEqual(validate(event, schema), [])

    def test_order_without_items_is_rejected_by_the_schema(self):
        event = build_event({"order_id": "o-2", "customer_id": "c-1", "items": []})
        schema = load_schema("order_event", event["schema_version"])
        self.assertTrue(validate(event, schema))


class EmitTest(unittest.TestCase):
    def test_one_line_per_order(self):
        out = io.StringIO()
        count = emit([ORDER, dict(ORDER, order_id="o-2")], out)
        lines = out.getvalue().splitlines()
        self.assertEqual((count, len(lines)), (2, 2))
        self.assertEqual(json.loads(lines[1])["order_id"], "o-2")

    def test_output_is_deterministic(self):
        first, second = io.StringIO(), io.StringIO()
        emit([ORDER], first)
        emit([ORDER], second)
        self.assertEqual(first.getvalue(), second.getvalue())


if __name__ == "__main__":
    unittest.main()
