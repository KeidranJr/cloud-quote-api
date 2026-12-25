"""Quote storage abstraction.

The handler depends only on the :class:`QuoteRepository` interface, so the
same code runs against DynamoDB in AWS and an in-memory store locally.

``boto3`` is imported lazily inside :class:`DynamoDBQuoteRepository` (and
only when no client is injected), so local tests need nothing beyond the
Python standard library. In Lambda, boto3 is provided by the runtime.
"""

from __future__ import annotations

import copy
import os
from abc import ABC, abstractmethod
from typing import Any, Mapping


class QuoteRepository(ABC):
    """Interface for storing and retrieving quote requests."""

    @abstractmethod
    def save(self, quote: dict[str, Any]) -> dict[str, Any]:
        """Persist ``quote`` and return the stored record."""

    @abstractmethod
    def get(self, quote_id: str) -> dict[str, Any] | None:
        """Return the quote with ``quote_id``, or ``None`` if absent."""


class InMemoryQuoteRepository(QuoteRepository):
    """Process-local repository for local runs and tests.

    Data is lost when the process exits; it is never used in AWS because
    Terraform sets ``REPOSITORY_BACKEND=dynamodb``.
    """

    def __init__(self) -> None:
        self._quotes: dict[str, dict[str, Any]] = {}

    def save(self, quote: dict[str, Any]) -> dict[str, Any]:
        self._quotes[quote["id"]] = copy.deepcopy(quote)
        return copy.deepcopy(quote)

    def get(self, quote_id: str) -> dict[str, Any] | None:
        quote = self._quotes.get(quote_id)
        return copy.deepcopy(quote) if quote is not None else None


class DynamoDBQuoteRepository(QuoteRepository):
    """DynamoDB-backed repository using the low-level boto3 client.

    Only ``PutItem`` and ``GetItem`` are used, which matches the
    least-privilege IAM policy in ``infra/main.tf``.
    """

    # Fields persisted for every quote. ``phone`` is optional.
    _STRING_FIELDS = (
        "id",
        "name",
        "email",
        "service_type",
        "message",
        "status",
        "created_at",
    )

    def __init__(self, table_name: str, client: Any | None = None) -> None:
        if not table_name:
            raise ValueError("table_name is required for DynamoDB repository")
        self._table_name = table_name
        if client is None:
            import boto3  # Lazy: not needed (or installed) for local tests.

            client = boto3.client("dynamodb")
        self._client = client

    def save(self, quote: dict[str, Any]) -> dict[str, Any]:
        self._client.put_item(
            TableName=self._table_name,
            Item=self._to_item(quote),
        )
        return copy.deepcopy(quote)

    def get(self, quote_id: str) -> dict[str, Any] | None:
        response = self._client.get_item(
            TableName=self._table_name,
            Key={"id": {"S": quote_id}},
        )
        item = response.get("Item")
        if not item:
            return None
        return self._from_item(item)

    @classmethod
    def _to_item(cls, quote: dict[str, Any]) -> dict[str, dict[str, str]]:
        item = {
            field: {"S": str(quote[field])}
            for field in cls._STRING_FIELDS
            if quote.get(field) is not None
        }
        if quote.get("phone"):
            item["phone"] = {"S": str(quote["phone"])}
        return item

    @classmethod
    def _from_item(cls, item: Mapping[str, Any]) -> dict[str, Any]:
        quote: dict[str, Any] = {
            field: item[field]["S"]
            for field in cls._STRING_FIELDS
            if field in item
        }
        quote["phone"] = item["phone"]["S"] if "phone" in item else None
        return quote


def get_repository_from_env(
    environ: Mapping[str, str] | None = None,
) -> QuoteRepository:
    """Build the repository selected by environment variables.

    ``REPOSITORY_BACKEND`` is ``memory`` (default, local) or ``dynamodb``
    (AWS). The DynamoDB backend also requires ``TABLE_NAME``.
    """
    env = os.environ if environ is None else environ
    backend = env.get("REPOSITORY_BACKEND", "memory").strip().lower()

    if backend == "memory":
        return InMemoryQuoteRepository()
    if backend == "dynamodb":
        table_name = env.get("TABLE_NAME", "").strip()
        if not table_name:
            raise ValueError(
                "TABLE_NAME environment variable is required when "
                "REPOSITORY_BACKEND=dynamodb"
            )
        return DynamoDBQuoteRepository(table_name=table_name)
    raise ValueError(
        f"Unsupported REPOSITORY_BACKEND: {backend!r} "
        "(expected 'memory' or 'dynamodb')"
    )
