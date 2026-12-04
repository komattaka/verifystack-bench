import unittest

from maskit import mask


class RuleTests(unittest.TestCase):
    def test_bearer(self):
        self.assertEqual(mask("Authorization: Bearer 3f9c7a1be2d84c50"), "Authorization: Bearer ***")

    def test_short_bearer_value_is_left_alone(self):
        self.assertEqual(mask("Bearer abc"), "Bearer abc")

    def test_aws_key_id(self):
        self.assertEqual(mask("key AKIAABCDEFGHIJKLMNOP rotated"), "key [REDACTED:aws-key] rotated")

    def test_email(self):
        self.assertEqual(mask("mail alice.smith+x@mail.example.co.uk sent"), "mail [REDACTED:email] sent")

    def test_card_groups(self):
        self.assertEqual(mask("card 4111 1111 1111 1111 x"), "card [REDACTED:card] x")
        self.assertEqual(mask("card 4111-1111-1111-1111 x"), "card [REDACTED:card] x")
        self.assertEqual(mask("card 4111111111111111 x"), "card [REDACTED:card] x")

    def test_secret_assign_equals_and_colon(self):
        self.assertEqual(mask("password=hunter2 user=bob"), "password=*** user=bob")
        self.assertEqual(mask("Token: abc123"), "Token: ***")
        self.assertEqual(mask("api_key = k-1234"), "api_key = ***")

    def test_prefixed_keys(self):
        self.assertEqual(mask("db_password=x1 csrf_token=y2"), "db_password=*** csrf_token=***")

    def test_plain_text_is_unchanged(self):
        for line in ["user logged in from 10.0.0.12", "GET /healthz 200 3ms", "tokens per second: 4200"]:
            self.assertEqual(mask(line), line)


if __name__ == "__main__":
    unittest.main()
