"""Input validation for quote requests.

Validation is deliberately dependency-free (Python standard library only) so
the same code runs in Lambda and in local unit tests.
"""

from __future__ import annotations

import re
from typing import Any

ALLOWED_SERVICE_TYPES = frozenset(
    {"consulting", "web-design", "it-support", "other"}
)

NAME_MIN_LENGTH = 2
NAME_MAX_LENGTH = 100
EMAIL_MAX_LENGTH = 254
MESSAGE_MIN_LENGTH = 10
MESSAGE_MAX_LENGTH = 2000

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^[+()\-.\s\d]{7,20}$")


def validate_quote_payload(
    payload: Any,
) -> tuple[dict[str, Any] | None, dict[str, list[str]]]:
    """Validate a decoded JSON payload.

    Returns ``(cleaned, {})`` on success or ``(None, errors)`` on failure,
    where ``errors`` maps a field name to a list of human-readable messages.
    Cleaned values are stripped of surrounding whitespace and the email is
    lowercased.
    """
    if not isinstance(payload, dict):
        return None, {"body": ["Request body must be a JSON object."]}

    errors: dict[str, list[str]] = {}
    cleaned: dict[str, Any] = {}

    # --- name -------------------------------------------------------------
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        errors["name"] = ["Name is required and must be a string."]
    else:
        name = name.strip()
        if not NAME_MIN_LENGTH <= len(name) <= NAME_MAX_LENGTH:
            errors["name"] = [
                f"Name must be between {NAME_MIN_LENGTH} and "
                f"{NAME_MAX_LENGTH} characters."
            ]
        else:
            cleaned["name"] = name

    # --- email ------------------------------------------------------------
    email = payload.get("email")
    if not isinstance(email, str) or not email.strip():
        errors["email"] = ["Email is required and must be a string."]
    else:
        email = email.strip().lower()
        if len(email) > EMAIL_MAX_LENGTH or not _EMAIL_RE.match(email):
            errors["email"] = ["Email must be a valid email address."]
        else:
            cleaned["email"] = email

    # --- service_type -----------------------------------------------------
    service_type = payload.get("service_type")
    if not isinstance(service_type, str) or not service_type.strip():
        errors["service_type"] = [
            "Service type is required and must be a string."
        ]
    else:
        service_type = service_type.strip().lower()
        if service_type not in ALLOWED_SERVICE_TYPES:
            allowed = ", ".join(sorted(ALLOWED_SERVICE_TYPES))
            errors["service_type"] = [
                f"Service type must be one of: {allowed}."
            ]
        else:
            cleaned["service_type"] = service_type

    # --- message ----------------------------------------------------------
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        errors["message"] = ["Message is required and must be a string."]
    else:
        message = message.strip()
        if not MESSAGE_MIN_LENGTH <= len(message) <= MESSAGE_MAX_LENGTH:
            errors["message"] = [
                f"Message must be between {MESSAGE_MIN_LENGTH} and "
                f"{MESSAGE_MAX_LENGTH} characters."
            ]
        else:
            cleaned["message"] = message

    # --- phone (optional) -------------------------------------------------
    phone = payload.get("phone")
    if phone is not None:
        if not isinstance(phone, str) or not _PHONE_RE.match(phone.strip()):
            errors["phone"] = [
                "Phone must be 7 to 20 characters using digits, spaces, "
                "and + ( ) - . only."
            ]
        else:
            cleaned["phone"] = phone.strip()
    else:
        cleaned["phone"] = None

    if errors:
        return None, errors
    return cleaned, {}
