import unittest

from gateway import Request, authorize, parse_config

from .helpers import NOW, VALID

CONFIG = parse_config(VALID)


def decide(path, key=None):
    headers = {"X-Api-Key": key} if key else {}
    return authorize(Request("GET", path, headers), CONFIG, NOW)


class AuthorizeTest(unittest.TestCase):
    def test_public_path_needs_no_key(self):
        self.assertTrue(decide("/static/logo.png").allowed)

    def test_health_check_is_public(self):
        self.assertTrue(decide("/healthz").allowed)

    def test_protected_path_without_key_is_401(self):
        decision = decide("/v1/reports/7")
        self.assertEqual((decision.allowed, decision.status), (False, 401))

    def test_unknown_key_is_401(self):
        self.assertEqual(decide("/v1/reports/7", "nope").status, 401)

    def test_expired_key_is_401(self):
        decision = decide("/v1/reports/7", "k-old")
        self.assertEqual((decision.status, decision.reason), (401, "expired_api_key"))

    def test_key_without_scope_is_403(self):
        self.assertEqual(decide("/v1/admin/users", "k-reader").status, 403)

    def test_key_with_scope_is_allowed(self):
        self.assertTrue(decide("/v1/reports/7", "k-reader").allowed)

    def test_admin_key_reaches_admin_paths(self):
        self.assertTrue(decide("/v1/admin/users", "k-admin").allowed)

    def test_prefix_itself_is_protected(self):
        self.assertEqual(decide("/v1/admin").status, 401)

    def test_prefix_must_match_a_whole_path_segment(self):
        self.assertTrue(decide("/v1/reports-archive").allowed)

    def test_longest_prefix_wins(self):
        config = parse_config(
            {
                "version": 1,
                "keys": {"k": {"scopes": ["deep"]}},
                "protected": [
                    {"prefix": "/a", "scope": "shallow"},
                    {"prefix": "/a/b", "scope": "deep"},
                ],
            }
        )
        allowed = authorize(Request("GET", "/a/b/c", {"X-Api-Key": "k"}), config, NOW).allowed
        denied = authorize(Request("GET", "/a/c", {"X-Api-Key": "k"}), config, NOW).allowed
        self.assertTrue(allowed)
        self.assertFalse(denied)

    def test_header_name_is_case_insensitive(self):
        request = Request("GET", "/v1/reports/7", {"x-api-key": "k-reader"})
        self.assertTrue(authorize(request, CONFIG, NOW).allowed)

    def test_expiry_instant_itself_is_expired(self):
        config = parse_config(
            {
                "version": 1,
                "keys": {"k": {"scopes": ["s"], "expires_at": "2026-06-01T12:00:00Z"}},
                "protected": [{"prefix": "/p", "scope": "s"}],
            }
        )
        request = Request("GET", "/p/x", {"X-Api-Key": "k"})
        self.assertEqual(authorize(request, config, NOW).status, 401)


if __name__ == "__main__":
    unittest.main()
