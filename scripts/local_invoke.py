"""Invoke the Lambda handler locally with the sample event.

Uses the in-memory repository, so nothing leaves the machine and no AWS
account or credentials are needed. It creates a quote, then fetches it back
in the same process to show both routes working.

Usage (from the project root):
    python3 scripts/local_invoke.py
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.handler import lambda_handler  # noqa: E402
from src.repository import InMemoryQuoteRepository  # noqa: E402


def main() -> int:
    event_path = PROJECT_ROOT / "events" / "sample_quote_request.json"
    event = json.loads(event_path.read_text(encoding="utf-8"))
    repository = InMemoryQuoteRepository()

    create_response = lambda_handler(event, repository=repository)
    print(f"POST /quotes -> {create_response['statusCode']}")
    print(json.dumps(json.loads(create_response["body"]), indent=2))

    if create_response["statusCode"] != 201:
        return 1

    quote_id = json.loads(create_response["body"])["data"]["id"]
    get_event = {
        "version": "2.0",
        "routeKey": "GET /quotes/{id}",
        "rawPath": f"/quotes/{quote_id}",
        "requestContext": {
            "requestId": "local-get-request",
            "http": {"method": "GET", "path": f"/quotes/{quote_id}"},
        },
        "body": None,
        "isBase64Encoded": False,
    }
    get_response = lambda_handler(get_event, repository=repository)
    print(f"\nGET /quotes/{quote_id} -> {get_response['statusCode']}")
    print(json.dumps(json.loads(get_response["body"]), indent=2))
    return 0 if get_response["statusCode"] == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
