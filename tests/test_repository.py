import unittest

from src.repository import (
    DynamoDBQuoteRepository,
    InMemoryQuoteRepository,
    get_repository_from_env,
)

QUOTE = {
    "id": "quote-123",
    "name": "Jordan Lee",
    "email": "jordan@example.com",
    "service_type": "consulting",
    "message": "I need help planning a cloud migration.",
    "phone": None,
    "status": "received",
    "created_at": "2026-12-25T00:00:00Z",
}


class FakeDynamoDBClient:
    """Minimal stand-in for the boto3 DynamoDB client (no boto3 needed)."""

    def __init__(self):
        self.items = {}
        self.put_calls = []
        self.get_calls = []

    def put_item(self, TableName, Item):
        self.put_calls.append((TableName, Item))
        self.items[Item["id"]["S"]] = Item
        return {}

    def get_item(self, TableName, Key):
        self.get_calls.append((TableName, Key))
        item = self.items.get(Key["id"]["S"])
        return {"Item": item} if item else {}


class InMemoryRepositoryTests(unittest.TestCase):
    def test_save_and_get_round_trip(self):
        repo = InMemoryQuoteRepository()
        saved = repo.save(dict(QUOTE))
        self.assertEqual(saved, QUOTE)
        self.assertEqual(repo.get("quote-123"), QUOTE)

    def test_get_missing_returns_none(self):
        self.assertIsNone(InMemoryQuoteRepository().get("missing"))

    def test_stored_record_is_isolated_from_caller_mutation(self):
        repo = InMemoryQuoteRepository()
        repo.save(dict(QUOTE))
        fetched = repo.get("quote-123")
        fetched["name"] = "Changed"
        self.assertEqual(repo.get("quote-123")["name"], "Jordan Lee")


class DynamoDBRepositoryTests(unittest.TestCase):
    def test_save_marshals_item_and_get_unmarshals_it(self):
        client = FakeDynamoDBClient()
        repo = DynamoDBQuoteRepository("quotes-table", client=client)

        repo.save(dict(QUOTE))

        table_name, item = client.put_calls[0]
        self.assertEqual(table_name, "quotes-table")
        self.assertEqual(item["id"], {"S": "quote-123"})
        self.assertEqual(item["email"], {"S": "jordan@example.com"})
        self.assertNotIn("phone", item)  # optional field omitted when None

        self.assertEqual(repo.get("quote-123"), QUOTE)
        self.assertEqual(
            client.get_calls[0],
            ("quotes-table", {"id": {"S": "quote-123"}}),
        )

    def test_get_missing_returns_none(self):
        repo = DynamoDBQuoteRepository(
            "quotes-table", client=FakeDynamoDBClient()
        )
        self.assertIsNone(repo.get("missing"))

    def test_empty_table_name_is_rejected(self):
        with self.assertRaises(ValueError):
            DynamoDBQuoteRepository("", client=FakeDynamoDBClient())


class RepositoryFactoryTests(unittest.TestCase):
    def test_default_backend_is_memory(self):
        self.assertIsInstance(
            get_repository_from_env({}), InMemoryQuoteRepository
        )

    def test_dynamodb_backend_requires_table_name(self):
        with self.assertRaises(ValueError):
            get_repository_from_env({"REPOSITORY_BACKEND": "dynamodb"})

    def test_unknown_backend_is_rejected(self):
        with self.assertRaises(ValueError):
            get_repository_from_env({"REPOSITORY_BACKEND": "postgres"})


if __name__ == "__main__":
    unittest.main()
