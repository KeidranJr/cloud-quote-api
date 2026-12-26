import unittest

from src.validation import validate_quote_payload

VALID = {
    "name": "Jordan Lee",
    "email": "Jordan@Example.com",
    "service_type": "web-design",
    "message": "I need a quote for a small business website.",
}


class ValidateQuotePayloadTests(unittest.TestCase):
    def test_valid_payload_is_cleaned(self):
        cleaned, errors = validate_quote_payload(
            {**VALID, "name": "  Jordan Lee  "}
        )
        self.assertEqual(errors, {})
        self.assertEqual(cleaned["name"], "Jordan Lee")
        self.assertEqual(cleaned["email"], "jordan@example.com")
        self.assertIsNone(cleaned["phone"])

    def test_valid_phone_is_kept(self):
        cleaned, errors = validate_quote_payload(
            {**VALID, "phone": "+1 (555) 010-2030"}
        )
        self.assertEqual(errors, {})
        self.assertEqual(cleaned["phone"], "+1 (555) 010-2030")

    def test_non_object_payload_is_rejected(self):
        cleaned, errors = validate_quote_payload(["not", "an", "object"])
        self.assertIsNone(cleaned)
        self.assertIn("body", errors)

    def test_missing_fields_are_all_reported(self):
        cleaned, errors = validate_quote_payload({})
        self.assertIsNone(cleaned)
        self.assertEqual(
            set(errors), {"name", "email", "service_type", "message"}
        )

    def test_invalid_email_is_rejected(self):
        _, errors = validate_quote_payload({**VALID, "email": "not-an-email"})
        self.assertIn("email", errors)

    def test_unknown_service_type_is_rejected(self):
        _, errors = validate_quote_payload(
            {**VALID, "service_type": "plumbing"}
        )
        self.assertIn("service_type", errors)

    def test_message_too_short_and_too_long_are_rejected(self):
        _, short_errors = validate_quote_payload({**VALID, "message": "hi"})
        self.assertIn("message", short_errors)

        _, long_errors = validate_quote_payload(
            {**VALID, "message": "x" * 2001}
        )
        self.assertIn("message", long_errors)

    def test_name_too_long_is_rejected(self):
        _, errors = validate_quote_payload({**VALID, "name": "x" * 101})
        self.assertIn("name", errors)

    def test_non_string_fields_are_rejected(self):
        _, errors = validate_quote_payload({**VALID, "name": 42, "email": None})
        self.assertIn("name", errors)
        self.assertIn("email", errors)

    def test_invalid_phone_is_rejected(self):
        _, errors = validate_quote_payload({**VALID, "phone": "call me!"})
        self.assertIn("phone", errors)

    def test_boundary_lengths_are_accepted(self):
        # Exactly at the limits should pass: name 2 and 100 chars,
        # message 10 and 2000 chars.
        for name in ("Jo", "x" * 100):
            cleaned, errors = validate_quote_payload({**VALID, "name": name})
            self.assertEqual(errors, {})
            self.assertEqual(cleaned["name"], name)

        for message in ("x" * 10, "x" * 2000):
            cleaned, errors = validate_quote_payload(
                {**VALID, "message": message}
            )
            self.assertEqual(errors, {})
            self.assertEqual(cleaned["message"], message)

    def test_whitespace_only_fields_are_rejected(self):
        _, errors = validate_quote_payload(
            {**VALID, "name": "   ", "message": "          "}
        )
        self.assertIn("name", errors)
        self.assertIn("message", errors)


if __name__ == "__main__":
    unittest.main()
