"""Database service and read-only farmer queries for `advisories`."""

from datetime import datetime
from typing import Any, Optional

from pymongo import DESCENDING

from config.database import COLLECTION_ADVISORIES
from utils.db_service import BaseCollectionService
from utils.validators import (
    is_valid_object_id,
    require_fields,
    to_bson_datetime,
    to_object_id,
    utc_now,
    validate_date_order,
    validate_enum,
)

ADVISORY_STATUSES = ("draft", "published")


def _format_advisory(doc: dict[str, Any]) -> dict[str, Any]:
    formatted = dict(doc)
    formatted["id"] = str(doc["_id"])
    return formatted


class AdvisoryService(BaseCollectionService):
    """Data-access helpers for the `advisories` collection."""

    collection_name = COLLECTION_ADVISORIES

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(
            data,
            (
                "officer_id",
                "title",
                "crop_name",
                "season",
                "growth_stage",
                "recommendations",
                "precautions",
                "valid_from",
                "valid_until",
                "status",
            ),
        )
        valid_from = to_bson_datetime(data["valid_from"])
        valid_until = to_bson_datetime(data["valid_until"])
        validate_date_order(valid_from, valid_until, "valid_from", "valid_until")
        return {
            "officer_id": to_object_id(data["officer_id"]),
            "title": str(data["title"]).strip(),
            "crop_name": str(data["crop_name"]).strip(),
            "crop_variety": (
                str(data["crop_variety"]).strip() if data.get("crop_variety") else None
            ),
            "season": str(data["season"]).strip(),
            "growth_stage": str(data["growth_stage"]).strip(),
            "recommendations": str(data["recommendations"]).strip(),
            "precautions": str(data["precautions"]).strip(),
            "valid_from": valid_from,
            "valid_until": valid_until,
            "status": validate_enum(data["status"], ADVISORY_STATUSES, "status"),
        }

    @staticmethod
    def _published_valid_query(now: Optional[datetime] = None) -> dict[str, Any]:
        current = now or utc_now()
        return {
            "status": "published",
            "valid_from": {"$lte": current},
            "valid_until": {"$gte": current},
        }

    def list_published_valid(
        self, now: Optional[datetime] = None, limit: int = 0
    ) -> list[dict[str, Any]]:
        """Return published advisories valid at `now` (read-only for farmers)."""
        docs = self.find_many(
            query=self._published_valid_query(now),
            sort=[("valid_from", DESCENDING)],
            limit=limit,
        )
        return [_format_advisory(d) for d in docs]

    def get_published_valid_by_id(
        self, advisory_id: Any, now: Optional[datetime] = None
    ) -> Optional[dict[str, Any]]:
        """Return a single published, currently valid advisory or None."""
        if not is_valid_object_id(advisory_id):
            return None
        query = {
            "_id": to_object_id(advisory_id),
            **self._published_valid_query(now),
        }
        doc = self.collection.find_one(query)
        return _format_advisory(doc) if doc else None

    def count_published_valid(self, now: Optional[datetime] = None) -> int:
        """Return count of published, currently valid advisories."""
        return self.collection.count_documents(self._published_valid_query(now))
