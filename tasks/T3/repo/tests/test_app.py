import copy
import unittest

from gateway import Gateway, Request

from .helpers import NOW, VALID, TempDir, write_config


def get(gateway, path, key=None):
    headers = {"X-Api-Key": key} if key else {}
    return gateway.handle(Request("GET", path, headers))


class GatewayTest(unittest.TestCase):
    def make(self, tmp, data=VALID):
        return Gateway(write_config(tmp, data), clock=lambda: NOW)

    def test_allowed_request_gets_200(self):
        with TempDir() as tmp:
            response = get(self.make(tmp), "/v1/reports/7", "k-reader")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body["path"], "/v1/reports/7")

    def test_denied_requests_carry_a_reason(self):
        with TempDir() as tmp:
            response = get(self.make(tmp), "/v1/reports/7")
        self.assertEqual(response.status, 401)
        self.assertEqual(response.body, {"error": "invalid_api_key"})

    def test_wrong_scope_gets_403(self):
        with TempDir() as tmp:
            self.assertEqual(get(self.make(tmp), "/v1/admin/x", "k-reader").status, 403)

    def test_public_path_gets_200(self):
        with TempDir() as tmp:
            self.assertEqual(get(self.make(tmp), "/healthz").status, 200)

    def test_default_clock_is_real_time(self):
        with TempDir() as tmp:
            gateway = Gateway(write_config(tmp, VALID))
            self.assertEqual(get(gateway, "/v1/reports/7", "k-reader").status, 200)
            self.assertEqual(get(gateway, "/v1/reports/7", "k-old").status, 401)

    def test_config_is_reread_on_every_request(self):
        with TempDir() as tmp:
            gateway = self.make(tmp)
            self.assertEqual(get(gateway, "/v1/reports/7", "k-reader").status, 200)
            revoked = copy.deepcopy(VALID)
            del revoked["keys"]["k-reader"]
            write_config(tmp, revoked)
            self.assertEqual(get(gateway, "/v1/reports/7", "k-reader").status, 401)

    def test_new_rule_applies_immediately(self):
        with TempDir() as tmp:
            gateway = self.make(tmp)
            self.assertEqual(get(gateway, "/v1/billing/1").status, 200)
            stricter = copy.deepcopy(VALID)
            stricter["protected"].append({"prefix": "/v1/billing", "scope": "billing"})
            write_config(tmp, stricter)
            self.assertEqual(get(gateway, "/v1/billing/1").status, 401)


if __name__ == "__main__":
    unittest.main()
