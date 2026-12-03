"""Database service and queries for `advisories` (officer management & farmer read-only)."""

import re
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


def extract_advisory_form(post_data) -> dict[str, str]:
    """Extract and strip advisory form fields from POST data."""
    return {
        "title": post_data.get("title", "").strip(),
        "crop_name": post_data.get("crop_name", "").strip(),
        "crop_variety": post_data.get("crop_variety", "").strip(),
        "season": post_data.get("season", "").strip(),
        "growth_stage": post_data.get("growth_stage", "").strip(),
        "recommendations": post_data.get("recommendations", "").strip(),
        "precautions": post_data.get("precautions", "").strip(),
        "valid_from": post_data.get("valid_from", "").strip(),
        "valid_until": post_data.get("valid_until", "").strip(),
        "status": post_data.get("status", "").strip().lower(),
    }


def advisory_to_form_data(advisory: dict[str, Any]) -> dict[str, str]:
    """Convert a MongoDB advisory document into initial HTML form values."""
    return {
        "title": advisory.get("title", ""),
        "crop_name": advisory.get("crop_name", ""),
        "crop_variety": advisory.get("crop_variety") or "",
        "season": advisory.get("season", ""),
        "growth_stage": advisory.get("growth_stage", ""),
        "recommendations": advisory.get("recommendations", ""),
        "precautions": advisory.get("precautions", ""),
        "valid_from": advisory["valid_from"].strftime("%Y-%m-%d") if advisory.get("valid_from") else "",
        "valid_until": advisory["valid_until"].strftime("%Y-%m-%d") if advisory.get("valid_until") else "",
        "status": advisory.get("status", "draft"),
    }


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

    # --- Agricultural Officer CRUD & Status Operations ---

    def create_for_officer(self, officer_id: Any, data: dict[str, Any]) -> Any:
        """Validate and insert a new advisory owned by `officer_id`."""
        payload = self.validate_payload({**data, "officer_id": officer_id})
        payload["published_at"] = utc_now() if payload["status"] == "published" else None
        return self.insert_one(payload)

    def list_for_officer(
        self,
        officer_id: Any,
        status: Optional[str] = None,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        limit: int = 0,
    ) -> list[dict[str, Any]]:
        """Return advisories owned by `officer_id`, with optional status filter and search."""
        if not is_valid_object_id(officer_id):
            return []
        query: dict[str, Any] = {"officer_id": to_object_id(officer_id)}
        if status in ADVISORY_STATUSES:
            query["status"] = status
        if search and search.strip():
            pattern = re.escape(search.strip())
            query["$or"] = [
                {"title": {"$regex": pattern, "$options": "i"}},
                {"crop_name": {"$regex": pattern, "$options": "i"}},
            ]
        docs = self.find_many(query=query, sort=[(sort_by, DESCENDING)], limit=limit)
        return [_format_advisory(d) for d in docs]

    def get_for_officer(
        self, advisory_id: Any, officer_id: Any
    ) -> Optional[dict[str, Any]]:
        """Return a single advisory only if it exists and belongs to `officer_id`."""
        if not is_valid_object_id(advisory_id) or not is_valid_object_id(officer_id):
            return None
        doc = self.collection.find_one(
            {"_id": to_object_id(advisory_id), "officer_id": to_object_id(officer_id)}
        )
        return _format_advisory(doc) if doc else None

    def update_for_officer(
        self, advisory_id: Any, officer_id: Any, data: dict[str, Any]
    ) -> bool:
        """Update an existing advisory owned by `officer_id`."""
        existing = self.get_for_officer(advisory_id, officer_id)
        if not existing:
            return False
        payload = self.validate_payload({**data, "officer_id": officer_id})
        if payload["status"] == "published":
            payload["published_at"] = existing.get("published_at") or utc_now()
        else:
            payload["published_at"] = None
        payload["updated_at"] = utc_now()
        self.collection.update_one(
            {"_id": to_object_id(advisory_id), "officer_id": to_object_id(officer_id)},
            {"$set": payload},
        )
        return True

    def set_status_for_officer(
        self, advisory_id: Any, officer_id: Any, new_status: str
    ) -> bool:
        """Publish or unpublish an advisory owned by `officer_id`."""
        validated = validate_enum(new_status, ADVISORY_STATUSES, "status")
        existing = self.get_for_officer(advisory_id, officer_id)
        if not existing:
            return False
        updates: dict[str, Any] = {
            "status": validated,
            "published_at": utc_now() if validated == "published" else None,
            "updated_at": utc_now(),
        }
        self.collection.update_one(
            {"_id": to_object_id(advisory_id), "officer_id": to_object_id(officer_id)},
            {"$set": updates},
        )
        return True

    def delete_for_officer(self, advisory_id: Any, officer_id: Any) -> bool:
        """Delete an advisory only if it belongs to `officer_id`."""
        if not is_valid_object_id(advisory_id) or not is_valid_object_id(officer_id):
            return False
        result = self.collection.delete_one(
            {"_id": to_object_id(advisory_id), "officer_id": to_object_id(officer_id)}
        )
        return result.deleted_count > 0

    def get_officer_dashboard_stats(self, officer_id: Any) -> dict[str, int]:
        """Compute summary card counts from MongoDB `advisories` for `officer_id`."""
        docs = self.list_for_officer(officer_id)
        total = len(docs)
        published = sum(1 for d in docs if d.get("status") == "published")
        draft = sum(1 for d in docs if d.get("status") == "draft")
        crops = {
            str(d.get("crop_name", "")).strip().lower()
            for d in docs
            if d.get("crop_name") and str(d.get("crop_name")).strip()
        }
        return {
            "total_advisories": total,
            "published_advisories": published,
            "draft_advisories": draft,
            "crop_categories_covered": len(crops),
        }
