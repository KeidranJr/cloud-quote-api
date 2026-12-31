import base64
import json
import unittest

from src.handler import MAX_BODY_BYTES, lambda_handler
from src.repository import InMemoryQuoteRepository

VALID_BODY = {
    "name": "Jordan Lee",
    "email": "jordan@example.com",
    "service_type": "web-design",
    "message": "I need a quote for a small business website.",
}


def make_event(method="POST", path="/quotes", body=None, **overrides):
    """Build an API Gateway HTTP API event (payload format 2.0)."""
    event = {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "headers": {"content-type": "application/json"},
        "requestContext": {
            "requestId": "test-request-1",
            "http": {"method": method, "path": path},
        },
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }
    event.update(overrides)
    return event


def parse(response):
    return json.loads(response["body"])


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.repo = InMemoryQuoteRepository()

    def test_post_creates_quote_and_returns_201(self):
        response = lambda_handler(
            make_event(body=VALID_BODY), repository=self.repo
        )
        self.assertEqual(response["statusCode"], 201)
        self.assertEqual(response["headers"]["X-Request-Id"], "test-request-1")
        self.assertEqual(
            response["headers"]["Content-Type"], "application/json"
        )

        body = parse(response)
        self.assertEqual(body["request_id"], "test-request-1")
        data = body["data"]
        self.assertTrue(data["id"])
        self.assertEqual(data["status"], "received")
        self.assertEqual(data["email"], "jordan@example.com")
        self.assertTrue(data["created_at"].endswith("Z"))
        # The record was actually stored.
        self.assertEqual(self.repo.get(data["id"])["name"], "Jordan Lee")

    def test_get_returns_created_quote(self):
        created = parse(
            lambda_handler(make_event(body=VALID_BODY), repository=self.repo)
        )["data"]
        response = lambda_handler(
            make_event(method="GET", path=f"/quotes/{created['id']}"),
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(parse(response)["data"]["id"], created["id"])

    def test_get_unknown_quote_returns_404(self):
        response = lambda_handler(
            make_event(method="GET", path="/quotes/does-not-exist"),
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 404)
        self.assertEqual(parse(response)["error"]["code"], "not_found")

    def test_invalid_json_returns_400(self):
        response = lambda_handler(
            make_event(body=None) | {"body": "{not json"},
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(parse(response)["error"]["code"], "invalid_json")

    def test_empty_body_returns_400(self):
        response = lambda_handler(make_event(body=None), repository=self.repo)
        self.assertEqual(response["statusCode"], 400)

    def test_oversized_body_returns_413_and_stores_nothing(self):
        # Padding past the cap, even though the JSON itself is well formed.
        oversized = json.dumps({**VALID_BODY, "message": "x" * MAX_BODY_BYTES})
        response = lambda_handler(
            make_event(body=None) | {"body": oversized},
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 413)
        self.assertEqual(parse(response)["error"]["code"], "payload_too_large")
        self.assertEqual(self.repo._quotes, {})

    def test_validation_failure_returns_422_with_details(self):
        response = lambda_handler(
            make_event(body={**VALID_BODY, "email": "bad"}),
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 422)
        error = parse(response)["error"]
        self.assertEqual(error["code"], "validation_error")
        self.assertIn("email", error["details"])

    def test_wrong_method_on_quotes_returns_405(self):
        response = lambda_handler(
            make_event(method="DELETE", path="/quotes"), repository=self.repo
        )
        self.assertEqual(response["statusCode"], 405)
        self.assertEqual(response["headers"]["Allow"], "POST")

    def test_wrong_method_on_quote_returns_405(self):
        response = lambda_handler(
            make_event(method="POST", path="/quotes/abc", body=VALID_BODY),
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 405)
        self.assertEqual(response["headers"]["Allow"], "GET")

    def test_unknown_route_returns_404(self):
        response = lambda_handler(
            make_event(method="GET", path="/nope"), repository=self.repo
        )
        self.assertEqual(response["statusCode"], 404)

    def test_base64_encoded_body_is_decoded(self):
        encoded = base64.b64encode(json.dumps(VALID_BODY).encode()).decode()
        response = lambda_handler(
            make_event(body=None) | {"body": encoded, "isBase64Encoded": True},
            repository=self.repo,
        )
        self.assertEqual(response["statusCode"], 201)

    def test_repository_failure_returns_generic_500(self):
        class ExplodingRepository(InMemoryQuoteRepository):
            def save(self, quote):
                raise RuntimeError("database is down: secret detail")

        with self.assertLogs("src.handler", level="ERROR"):
            response = lambda_handler(
                make_event(body=VALID_BODY), repository=ExplodingRepository()
            )
        self.assertEqual(response["statusCode"], 500)
        body = parse(response)
        self.assertEqual(body["error"]["code"], "internal_error")
        self.assertNotIn("secret detail", response["body"])


if __name__ == "__main__":
    unittest.main()
