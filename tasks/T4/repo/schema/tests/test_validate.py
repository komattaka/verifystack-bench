import unittest

from schema import load_schema, validate

STRICT = {
    "type": "object",
    "required": ["a"],
    "additionalProperties": False,
    "properties": {"a": {"type": "integer", "minimum": 1}, "b": {"type": "string", "minLength": 2}},
}


class ValidatorTest(unittest.TestCase):
    def test_valid_instance(self):
        self.assertEqual(validate({"a": 1, "b": "xy"}, STRICT), [])

    def test_missing_required(self):
        self.assertTrue(validate({}, STRICT))

    def test_wrong_type(self):
        self.assertTrue(validate({"a": "1"}, STRICT))

    def test_float_is_not_an_integer(self):
        self.assertTrue(validate({"a": 1.0}, STRICT))

    def test_bool_is_not_an_integer(self):
        self.assertTrue(validate({"a": True}, STRICT))

    def test_bool_is_not_a_number(self):
        self.assertTrue(validate(True, {"type": "number"}))

    def test_minimum(self):
        self.assertTrue(validate({"a": 0}, STRICT))

    def test_min_length(self):
        self.assertTrue(validate({"a": 1, "b": "x"}, STRICT))

    def test_additional_property_rejected(self):
        self.assertTrue(validate({"a": 1, "c": 1}, STRICT))

    def test_enum(self):
        self.assertTrue(validate(3, {"enum": [1, 2]}))
        self.assertEqual(validate(2, {"enum": [1, 2]}), [])

    def test_array_items_are_validated(self):
        schema = {"type": "array", "minItems": 1, "items": {"type": "integer"}}
        self.assertEqual(validate([1, 2], schema), [])
        self.assertTrue(validate([1, "x"], schema))
        self.assertTrue(validate([], schema))

    def test_errors_name_the_path(self):
        errors = validate({"a": "x"}, STRICT)
        self.assertTrue(errors[0].startswith("$.a"))


class SchemaFilesTest(unittest.TestCase):
    def test_order_event_v1_loads(self):
        schema = load_schema("order_event", 1)
        self.assertEqual(schema["type"], "object")

    def test_missing_version_raises(self):
        with self.assertRaises(FileNotFoundError):
            load_schema("order_event", 99)


if __name__ == "__main__":
    unittest.main()
