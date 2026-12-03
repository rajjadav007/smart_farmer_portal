"""Administrator monitoring, advisory management, and MongoDB aggregation reports."""

import math
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from pymongo import DESCENDING

from accounts.services import sanitize_user
from activities.services import ACTIVITY_TYPES
from advisories.services import ADVISORY_STATUSES, AdvisoryService
from crops.services import CROP_STATUSES
from farmers.services import FarmerService
from utils.validators import is_valid_object_id, to_bson_datetime, to_object_id, utc_now, validate_enum

DEFAULT_PER_PAGE = 15


def _parse_page(raw_page: Any) -> int:
    try:
        page = int(raw_page)
        return page if page >= 1 else 1
    except (TypeError, ValueError):
        return 1


def paginate_query(
    collection,
    query: dict[str, Any],
    sort: list[tuple[str, int]],
    page: int = 1,
    per_page: int = DEFAULT_PER_PAGE,
) -> dict[str, Any]:
    """Execute a paginated PyMongo find query and return items + pagination metadata."""
    page = _parse_page(page)
    total = collection.count_documents(query)
    total_pages = max(1, math.ceil(total / per_page)) if total else 1
    page = min(page, total_pages)
    skip = (page - 1) * per_page

    cursor = collection.find(query)
    if sort:
        cursor = cursor.sort(sort)
    if hasattr(cursor, "skip"):
        cursor = cursor.skip(skip)
    if hasattr(cursor, "limit"):
        cursor = cursor.limit(per_page)
    items = list(cursor)
    if not hasattr(cursor, "skip") and skip:
        items = items[skip : skip + per_page]

    return {
        "items": items,
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "prev_page": page - 1,
        "next_page": page + 1,
    }


def merge_farmer_doc(user: dict[str, Any], profile: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Combine sanitized user account and farmer profile fields for display."""
    prof = profile or {}
    return {
        **sanitize_user(user),
        "id": str(user["_id"]),
        "mobile": prof.get("mobile", ""),
        "village": prof.get("village", ""),
        "district": prof.get("district", ""),
        "state": prof.get("state", ""),
        "land_area": prof.get("land_area", ""),
        "land_unit": prof.get("land_unit", ""),
    }


def _group_counts(collection, field: str, default_label: str) -> list[dict[str, Any]]:
    """Run a simple MongoDB $group + $sort count aggregation on a single field."""
    rows = list(
        collection.aggregate(
            [
                {"$group": {"_id": {"$ifNull": [f"${field}", default_label]}, "count": {"$sum": 1}}},
                {"$sort": {"count": -1, "_id": 1}},
            ]
        )
    )
    return [{"label": str(r["_id"] or default_label), "count": int(r["count"])} for r in rows]


class AdminMonitoringMixin:
    """Monitoring, advisory moderation, and report aggregations for AdminService."""

    def _batch_map(self, collection, ids: list[Any], sanitize: bool = False) -> dict[str, dict[str, Any]]:
        unique_ids = list({doc_id for doc_id in ids if doc_id is not None})
        if not unique_ids:
            return {}
        docs = collection.find({"_id": {"$in": unique_ids}})
        return {
            str(d["_id"]): (sanitize_user(d) if sanitize else d)
            for d in docs
        }

    def list_crops(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        season: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if status and status in CROP_STATUSES:
            query["status"] = status
        if season and season.strip():
            query["season"] = {"$regex": f"^{re.escape(season.strip())}$", "$options": "i"}
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"crop_name": {"$regex": escaped, "$options": "i"}},
                {"variety": {"$regex": escaped, "$options": "i"}},
            ]

        paged = paginate_query(self.crops, query, [("created_at", DESCENDING)], page, per_page)
        user_map = self._batch_map(self.users, [c.get("farmer_id") for c in paged["items"]], sanitize=True)
        paged["items"] = [
            {
                **c,
                "id": str(c["_id"]),
                "farmer_id_str": str(c.get("farmer_id", "")),
                "farmer_name": user_map.get(str(c.get("farmer_id")), {}).get("full_name", "Unknown Farmer"),
            }
            for c in paged["items"]
        ]
        return paged

    def get_crop_detail(self, crop_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(crop_id):
            return None
        crop = self.crops.find_one({"_id": to_object_id(crop_id)})
        if not crop:
            return None

        farmer_user = self.users.find_one({"_id": crop.get("farmer_id")})
        farmer_prof = FarmerService().get_by_user_id(crop.get("farmer_id"))
        activities = [
            {**a, "id": str(a["_id"])}
            for a in self.activities.find({"crop_id": crop["_id"]}).sort([("activity_date", DESCENDING)])
        ]
        return {
            "crop": {**crop, "id": str(crop["_id"])},
            "farmer": merge_farmer_doc(farmer_user, farmer_prof) if farmer_user else None,
            "activities": activities,
        }

    def list_activities(
        self,
        search: Optional[str] = None,
        activity_type: Optional[str] = None,
        activity_date: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if activity_type and activity_type in ACTIVITY_TYPES:
            query["activity_type"] = activity_type
        if activity_date and activity_date.strip():
            try:
                day_start = to_bson_datetime(activity_date.strip())
                query["activity_date"] = {
                    "$gte": day_start,
                    "$lte": day_start + timedelta(days=1) - timedelta(microseconds=1),
                }
            except ValueError:
                pass
        if search and search.strip():
            escaped = re.escape(search.strip())
            crop_ids = [c["_id"] for c in self.crops.find({"crop_name": {"$regex": escaped, "$options": "i"}})]
            farmer_ids = [
                f["_id"]
                for f in self.users.find({"role": "farmer", "full_name": {"$regex": escaped, "$options": "i"}})
            ]
            or_clauses: list[dict[str, Any]] = [
                {"activity_name": {"$regex": escaped, "$options": "i"}},
                {"description": {"$regex": escaped, "$options": "i"}},
            ]
            if crop_ids:
                or_clauses.append({"crop_id": {"$in": crop_ids}})
            if farmer_ids:
                or_clauses.append({"farmer_id": {"$in": farmer_ids}})
            query["$or"] = or_clauses

        paged = paginate_query(
            self.activities,
            query,
            [("activity_date", DESCENDING), ("created_at", DESCENDING)],
            page,
            per_page,
        )
        user_map = self._batch_map(self.users, [a.get("farmer_id") for a in paged["items"]], sanitize=True)
        crop_map = self._batch_map(self.crops, [a.get("crop_id") for a in paged["items"]])
        paged["items"] = [
            {
                **a,
                "id": str(a["_id"]),
                "farmer_id_str": str(a.get("farmer_id", "")),
                "farmer_name": user_map.get(str(a.get("farmer_id")), {}).get("full_name", "Unknown Farmer"),
                "crop_id_str": str(a.get("crop_id", "")),
                "crop_name": crop_map.get(str(a.get("crop_id")), {}).get("crop_name", "Unknown Crop"),
            }
            for a in paged["items"]
        ]
        return paged

    def get_activity_detail(self, activity_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(activity_id):
            return None
        act = self.activities.find_one({"_id": to_object_id(activity_id)})
        if not act:
            return None
        crop = self.crops.find_one({"_id": act.get("crop_id")})
        farmer_user = self.users.find_one({"_id": act.get("farmer_id")})
        farmer_prof = FarmerService().get_by_user_id(act.get("farmer_id"))
        return {
            "activity": {**act, "id": str(act["_id"])},
            "crop": {**crop, "id": str(crop["_id"])} if crop else None,
            "farmer": merge_farmer_doc(farmer_user, farmer_prof) if farmer_user else None,
        }

    def list_advisories(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if status and status in ADVISORY_STATUSES:
            query["status"] = status
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"title": {"$regex": escaped, "$options": "i"}},
                {"crop_name": {"$regex": escaped, "$options": "i"}},
            ]

        paged = paginate_query(self.advisories, query, [("created_at", DESCENDING)], page, per_page)
        officer_map = self._batch_map(
            self.users, [a.get("officer_id") for a in paged["items"]], sanitize=True
        )
        paged["items"] = [
            {
                **a,
                "id": str(a["_id"]),
                "officer_id_str": str(a.get("officer_id", "")),
                "officer_name": officer_map.get(str(a.get("officer_id")), {}).get(
                    "full_name", "Agricultural Officer"
                ),
            }
            for a in paged["items"]
        ]
        return paged

    def get_advisory_detail(self, advisory_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(advisory_id):
            return None
        adv = self.advisories.find_one({"_id": to_object_id(advisory_id)})
        if not adv:
            return None
        officer = self.users.find_one({"_id": adv.get("officer_id")})
        return {
            "advisory": {**adv, "id": str(adv["_id"])},
            "officer": {**sanitize_user(officer), "id": str(officer["_id"])} if officer else None,
        }

    def update_advisory(self, advisory_id: str, data: dict[str, Any]) -> bool:
        if not is_valid_object_id(advisory_id):
            return False
        existing = self.advisories.find_one({"_id": to_object_id(advisory_id)})
        if not existing:
            return False
        payload = AdvisoryService.validate_payload({**data, "officer_id": existing["officer_id"]})
        payload["published_at"] = (
            (existing.get("published_at") or utc_now()) if payload["status"] == "published" else None
        )
        payload["updated_at"] = utc_now()
        self.advisories.update_one({"_id": existing["_id"]}, {"$set": payload})
        return True

    def set_advisory_status(self, advisory_id: str, status: str) -> bool:
        if not is_valid_object_id(advisory_id):
            return False
        validate_enum(status, ADVISORY_STATUSES, "status")
        existing = self.advisories.find_one({"_id": to_object_id(advisory_id)})
        if not existing:
            return False
        self.advisories.update_one(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "status": status,
                    "published_at": utc_now() if status == "published" else None,
                    "updated_at": utc_now(),
                }
            },
        )
        return True

    def delete_advisory(self, advisory_id: str) -> bool:
        if not is_valid_object_id(advisory_id):
            return False
        return self.advisories.delete_one({"_id": to_object_id(advisory_id)}).deleted_count > 0

    def get_reports_data(self) -> dict[str, Any]:
        """Compute report breakdowns directly via MongoDB aggregation pipelines."""
        adv_rows = _group_counts(self.advisories, "status", "draft")
        adv_map = {r["label"]: r["count"] for r in adv_rows}
        return {
            "farmers_by_district": _group_counts(self.farmers, "district", "Unspecified"),
            "crops_by_name": _group_counts(self.crops, "crop_name", "Unspecified"),
            "crops_by_status": _group_counts(self.crops, "status", "unknown"),
            "activities_by_type": _group_counts(self.activities, "activity_type", "other"),
            "advisories_by_status": adv_rows,
            "advisory_published_count": adv_map.get("published", 0),
            "advisory_draft_count": adv_map.get("draft", 0),
        }
