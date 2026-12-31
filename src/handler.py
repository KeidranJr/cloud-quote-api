"""AWS Lambda handler for the quote request API.

Designed for an API Gateway HTTP API using payload format version 2.0:

- ``POST /quotes``       create a quote request  -> 201
- ``GET  /quotes/{id}``  fetch a quote request   -> 200 / 404

Responses are structured JSON. Success bodies use ``{"data": ...}`` and
error bodies use ``{"error": {"code", "message", "details"?}}``; both carry
the ``request_id`` so a client report can be matched to the logs.

Personal data from the request (name, email, message) is never logged.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote

from src.repository import QuoteRepository, get_repository_from_env
from src.validation import validate_quote_payload

logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

_QUOTE_PATH_RE = re.compile(r"^/quotes/([^/]+)$")

# A valid quote is small: the longest fields are a 2000-character message,
# a 254-character email, and a 100-character name. Cap the raw body well
# above that total so oversized payloads are rejected before JSON parsing
# spends Lambda time and memory on input that can never validate.
MAX_BODY_BYTES = 16 * 1024

# Cached across warm Lambda invocations; built lazily on first use.
_REPOSITORY: QuoteRepository | None = None


def _get_repository() -> QuoteRepository:
    global _REPOSITORY
    if _REPOSITORY is None:
        _REPOSITORY = get_repository_from_env()
    return _REPOSITORY


def _log(level: int, event_name: str, **fields: Any) -> None:
    logger.log(level, json.dumps({"event": event_name, **fields}))


def _response(
    status_code: int,
    body: dict[str, Any],
    request_id: str,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "X-Request-Id": request_id,
    }
    if extra_headers:
        headers.update(extra_headers)
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(body),
        "isBase64Encoded": False,
    }


def _error(
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    details: dict[str, list[str]] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return _response(
        status_code,
        {"error": error, "request_id": request_id},
        request_id,
        extra_headers=extra_headers,
    )


def _request_id(event: dict[str, Any]) -> str:
    request_context = event.get("requestContext") or {}
    return request_context.get("requestId") or str(uuid.uuid4())


def _method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    """Extract method/path from a payload format 2.0 event.

    Falls back to the REST API (v1) fields so the handler is easy to invoke
    with hand-written test events.
    """
    request_context = event.get("requestContext") or {}
    http = request_context.get("http") or {}
    method = (http.get("method") or event.get("httpMethod") or "").upper()
    path = http.get("path") or event.get("rawPath") or event.get("path") or ""
    return method, path


def _decode_body(event: dict[str, Any]) -> str | None:
    body = event.get("body")
    if body is None:
        return None
    if event.get("isBase64Encoded"):
        return base64.b64decode(body).decode("utf-8")
    return body


def _create_quote(
    event: dict[str, Any], repository: QuoteRepository, request_id: str
) -> dict[str, Any]:
    raw_body = _decode_body(event)
    if raw_body is None or not raw_body.strip():
        return _error(
            400, "invalid_json", "Request body must be valid JSON.", request_id
        )
    if len(raw_body.encode("utf-8")) > MAX_BODY_BYTES:
        return _error(
            413,
            "payload_too_large",
            f"Request body must be at most {MAX_BODY_BYTES} bytes.",
            request_id,
        )
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error(
            400, "invalid_json", "Request body must be valid JSON.", request_id
        )

    cleaned, errors = validate_quote_payload(payload)
    if errors or cleaned is None:
        return _error(
            422,
            "validation_error",
            "Quote request failed validation.",
            request_id,
            details=errors,
        )

    quote = {
        "id": str(uuid.uuid4()),
        **cleaned,
        "status": "received",
        "created_at": datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    saved = repository.save(quote)
    _log(
        logging.INFO,
        "quote_created",
        request_id=request_id,
        quote_id=saved["id"],
        service_type=saved["service_type"],
    )
    return _response(201, {"data": saved, "request_id": request_id}, request_id)


def _get_quote(
    quote_id: str, repository: QuoteRepository, request_id: str
) -> dict[str, Any]:
    quote = repository.get(unquote(quote_id))
    if quote is None:
        return _error(404, "not_found", "Quote request not found.", request_id)
    return _response(200, {"data": quote, "request_id": request_id}, request_id)


def lambda_handler(
    event: Any,
    context: Any = None,
    repository: QuoteRepository | None = None,
) -> dict[str, Any]:
    """Lambda entry point. ``repository`` is injectable for unit tests."""
    if not isinstance(event, dict):
        request_id = str(uuid.uuid4())
        return _error(400, "invalid_event", "Event must be an object.", request_id)

    request_id = _request_id(event)
    method, path = _method_and_path(event)
    _log(
        logging.INFO,
        "request_received",
        request_id=request_id,
        method=method,
        path=path,
    )

    try:
        repo = repository if repository is not None else _get_repository()

        if path == "/quotes":
            if method != "POST":
                return _error(
                    405,
                    "method_not_allowed",
                    "Only POST is allowed on /quotes.",
                    request_id,
                    extra_headers={"Allow": "POST"},
                )
            return _create_quote(event, repo, request_id)

        match = _QUOTE_PATH_RE.match(path)
        if match:
            if method != "GET":
                return _error(
                    405,
                    "method_not_allowed",
                    "Only GET is allowed on /quotes/{id}.",
                    request_id,
                    extra_headers={"Allow": "GET"},
                )
            return _get_quote(match.group(1), repo, request_id)

        return _error(404, "not_found", "Route not found.", request_id)
    except Exception:
        # Log the traceback server-side; return a generic message so internal
        # details never leak to the client.
        logger.exception(
            json.dumps({"event": "unhandled_error", "request_id": request_id})
        )
        return _error(
            500, "internal_error", "Internal server error.", request_id
        )
