"""Shared BSON ObjectId, date, email, and schema validation helpers."""

import re
from datetime import date, datetime, time, timezone
from typing import Any, Iterable

from bson import ObjectId
from bson.errors import InvalidId

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utc_now() -> datetime:
    """Return current UTC datetime for BSON Date storage."""
    return datetime.now(timezone.utc)


def is_valid_object_id(value: Any) -> bool:
    """Return True if value is a valid ObjectId or 24-char hex ObjectId string."""
    if isinstance(value, ObjectId):
        return True
    if isinstance(value, str):
        return ObjectId.is_valid(value)
    return False


def to_object_id(value: str | ObjectId) -> ObjectId:
    """Convert a string or ObjectId to BSON ObjectId, raising ValueError if invalid."""
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        try:
            return ObjectId(value)
        except InvalidId as exc:
            raise ValueError(f"Invalid ObjectId: {value!r}") from exc
    raise ValueError(f"Invalid ObjectId: {value!r}")


def normalize_email(email: str) -> str:
    """Strip, lowercase, and validate email format."""
    if not isinstance(email, str):
        raise ValueError("Email must be a string.")
    cleaned = email.strip().lower()
    if not cleaned or not _EMAIL_RE.match(cleaned):
        raise ValueError(f"Invalid email address: {email!r}")
    return cleaned


def require_fields(data: dict[str, Any], required_fields: Iterable[str]) -> None:
    """Raise ValueError if any required field is missing, None, or blank string."""
    missing = [
        field
        for field in required_fields
        if field not in data
        or data[field] is None
        or (isinstance(data[field], str) and not data[field].strip())
    ]
    if missing:
        raise ValueError(f"Missing required field(s): {', '.join(missing)}")


def validate_enum(value: str, allowed: Iterable[str], field_name: str) -> str:
    """Validate that value is one of the allowed enum values."""
    allowed_tuple = tuple(allowed)
    if value not in allowed_tuple:
        raise ValueError(
            f"Invalid {field_name}: {value!r}. Allowed: {', '.join(allowed_tuple)}"
        )
    return value


def to_bson_datetime(value: datetime | date | str) -> datetime:
    """Convert datetime, date, or ISO-8601 string to timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid date/datetime string: {value!r}") from exc
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported date type: {type(value).__name__}")


def validate_date_order(
    start: datetime,
    end: datetime,
    start_name: str = "start_date",
    end_name: str = "end_date",
) -> None:
    """Ensure start <= end, raising ValueError otherwise."""
    if to_bson_datetime(start) > to_bson_datetime(end):
        raise ValueError(f"{end_name} must be on or after {start_name}.")
