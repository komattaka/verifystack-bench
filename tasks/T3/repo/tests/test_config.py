import copy
import unittest
from datetime import datetime

from gateway import ConfigError, load_config, parse_config

from .helpers import VALID, TempDir, write_config


class ParseConfigTest(unittest.TestCase):
    def test_parses_keys(self):
        config = parse_config(VALID)
        self.assertEqual(set(config.keys), {"k-reader", "k-admin", "k-old"})
        self.assertEqual(config.keys["k-admin"].scopes, frozenset({"reports:read", "admin"}))

    def test_parses_expiry(self):
        config = parse_config(VALID)
        self.assertEqual(config.keys["k-reader"].expires_at, datetime(2099, 1, 1))
        self.assertIsNone(config.keys["k-admin"].expires_at)

    def test_parses_rules_in_order(self):
        config = parse_config(VALID)
        self.assertEqual([r.prefix for r in config.rules], ["/v1/reports", "/v1/admin"])
        self.assertEqual(config.rules[1].scope, "admin")

    def test_unsupported_version_is_a_config_error(self):
        data = copy.deepcopy(VALID)
        data["version"] = 2
        with self.assertRaises(ConfigError):
            parse_config(data)

    def test_missing_version_is_a_config_error(self):
        data = copy.deepcopy(VALID)
        del data["version"]
        with self.assertRaises(ConfigError):
            parse_config(data)

    def test_empty_protected_list_is_allowed(self):
        data = copy.deepcopy(VALID)
        data["protected"] = []
        self.assertEqual(parse_config(data).rules, ())


class LoadConfigTest(unittest.TestCase):
    def test_loads_from_file(self):
        with TempDir() as tmp:
            config = load_config(write_config(tmp, VALID))
        self.assertIn("k-reader", config.keys)

    def test_missing_file_raises_oserror(self):
        with TempDir() as tmp:
            with self.assertRaises(OSError):
                load_config(tmp + "/nope.json")


if __name__ == "__main__":
    unittest.main()
