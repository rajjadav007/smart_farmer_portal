"""Administrator database services, aggregations, and management operations using PyMongo."""

import math
import re
from datetime import datetime, time, timedelta, timezone
from typing import Any, Optional

from bson import ObjectId
from pymongo import DESCENDING

from accounts.services import (
    USER_ROLES,
    UserService,
    sanitize_user,
    validate_mobile_number,
)
from activities.services import ACTIVITY_TYPES, FarmActivityService
from advisories.services import ADVISORY_STATUSES, AdvisoryService
from config.database import (
    COLLECTION_ADVISORIES,
    COLLECTION_CROPS,
    COLLECTION_FARM_ACTIVITIES,
    COLLECTION_FARMERS,
    COLLECTION_USERS,
    get_collection,
)
from crops.services import CROP_STATUSES, CropService
from farmers.services import FarmerService
from utils.validators import (
    is_valid_object_id,
    require_fields,
    to_bson_datetime,
    to_object_id,
    utc_now,
    validate_enum,
)

DEFAULT_PER_PAGE = 15


def _parse_page(raw_page: Any) -> int:
    try:
        page = int(raw_page)
        return page if page >= 1 else 1
    except (TypeError, ValueError):
        return 1


def _paginate(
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
    if page > total_pages:
        page = total_pages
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


def _batch_user_map(user_ids: list[ObjectId]) -> dict[str, dict[str, Any]]:
    """Fetch sanitized user documents in a single $in query keyed by str(_id)."""
    unique_ids = list({uid for uid in user_ids if isinstance(uid, ObjectId)})
    if not unique_ids:
        return {}
    users = get_collection(COLLECTION_USERS).find({"_id": {"$in": unique_ids}})
    return {str(u["_id"]): sanitize_user(u) for u in users}


def _batch_crop_map(crop_ids: list[ObjectId]) -> dict[str, dict[str, Any]]:
    """Fetch crop documents in a single $in query keyed by str(_id)."""
    unique_ids = list({cid for cid in crop_ids if isinstance(cid, ObjectId)})
    if not unique_ids:
        return {}
    crops = get_collection(COLLECTION_CROPS).find({"_id": {"$in": unique_ids}})
    return {str(c["_id"]): c for c in crops}


class AdminService:
    """Centralized administrator operations across all MongoDB collections."""

    def __init__(self) -> None:
        self.users = get_collection(COLLECTION_USERS)
        self.farmers = get_collection(COLLECTION_FARMERS)
        self.crops = get_collection(COLLECTION_CROPS)
        self.activities = get_collection(COLLECTION_FARM_ACTIVITIES)
        self.advisories = get_collection(COLLECTION_ADVISORIES)

    # ------------------------------------------------------------------
    # 1. Dashboard Summary
    # ------------------------------------------------------------------
    def get_dashboard_summary(self) -> dict[str, Any]:
        """Return real MongoDB counts and recent records for the admin dashboard."""
        stats = {
            "total_farmers": self.users.count_documents({"role": "farmer"}),
            "total_officers": self.users.count_documents({"role": "officer"}),
            "total_crops": self.crops.count_documents({}),
            "total_activities": self.activities.count_documents({}),
            "total_advisories": self.advisories.count_documents({}),
            "active_users": self.users.count_documents({"is_active": True}),
            "published_advisories": self.advisories.count_documents({"status": "published"}),
            "draft_advisories": self.advisories.count_documents({"status": "draft"}),
        }

        # Recent farmers
        recent_farmer_users = list(
            self.users.find({"role": "farmer"}).sort([("created_at", DESCENDING)]).limit(5)
        )
        farmer_uids = [u["_id"] for u in recent_farmer_users]
        farmer_profiles = (
            {
                str(f["user_id"]): f
                for f in self.farmers.find({"user_id": {"$in": farmer_uids}})
            }
            if farmer_uids
            else {}
        )
        recent_farmers = []
        for u in recent_farmer_users:
            uid_str = str(u["_id"])
            prof = farmer_profiles.get(uid_str, {})
            recent_farmers.append(
                {
                    **sanitize_user(u),
                    "id": uid_str,
                    "mobile": prof.get("mobile", ""),
                    "village": prof.get("village", ""),
                    "district": prof.get("district", ""),
                    "land_area": prof.get("land_area", ""),
                    "land_unit": prof.get("land_unit", ""),
                }
            )

        # Recent crops
        recent_crop_docs = list(
            self.crops.find({}).sort([("created_at", DESCENDING)]).limit(5)
        )
        crop_user_map = _batch_user_map([c.get("farmer_id") for c in recent_crop_docs])
        recent_crops = [
            {
                **c,
                "id": str(c["_id"]),
                "farmer_name": crop_user_map.get(str(c.get("farmer_id")), {}).get(
                    "full_name", "Unknown Farmer"
                ),
            }
            for c in recent_crop_docs
        ]

        # Recent activities
        recent_act_docs = list(
            self.activities.find({})
            .sort([("activity_date", DESCENDING), ("created_at", DESCENDING)])
            .limit(5)
        )
        act_user_map = _batch_user_map([a.get("farmer_id") for a in recent_act_docs])
        act_crop_map = _batch_crop_map([a.get("crop_id") for a in recent_act_docs])
        recent_activities = [
            {
                **a,
                "id": str(a["_id"]),
                "farmer_name": act_user_map.get(str(a.get("farmer_id")), {}).get(
                    "full_name", "Unknown Farmer"
                ),
                "crop_name": act_crop_map.get(str(a.get("crop_id")), {}).get(
                    "crop_name", "Unknown Crop"
                ),
            }
            for a in recent_act_docs
        ]

        # Recent advisories
        recent_adv_docs = list(
            self.advisories.find({}).sort([("created_at", DESCENDING)]).limit(5)
        )
        adv_user_map = _batch_user_map([a.get("officer_id") for a in recent_adv_docs])
        recent_advisories = [
            {
                **a,
                "id": str(a["_id"]),
                "officer_name": adv_user_map.get(str(a.get("officer_id")), {}).get(
                    "full_name", "Agricultural Officer"
                ),
            }
            for a in recent_adv_docs
        ]

        return {
            "stats": stats,
            "recent_farmers": recent_farmers,
            "recent_crops": recent_crops,
            "recent_activities": recent_activities,
            "recent_advisories": recent_advisories,
        }

    # ------------------------------------------------------------------
    # 2. User Management
    # ------------------------------------------------------------------
    def list_users(
        self,
        search: Optional[str] = None,
        role: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if role and role in USER_ROLES:
            query["role"] = role
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"full_name": {"$regex": escaped, "$options": "i"}},
                {"email": {"$regex": escaped, "$options": "i"}},
            ]

        paged = _paginate(
            self.users, query, [("created_at", DESCENDING)], page=page, per_page=per_page
        )
        paged["items"] = [{**sanitize_user(u), "id": str(u["_id"])} for u in paged["items"]]
        return paged

    def get_user_detail(self, user_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(user_id):
            return None
        user = self.users.find_one({"_id": to_object_id(user_id)})
        if not user:
            return None
        sanitized = sanitize_user(user)
        sanitized["id"] = str(user["_id"])
        sanitized["mobile"] = sanitized.get("mobile", "")

        farmer_profile = None
        advisory_count = 0
        if sanitized.get("role") == "farmer":
            farmer_profile = FarmerService().get_by_user_id(user["_id"])
            if farmer_profile and not sanitized["mobile"]:
                sanitized["mobile"] = farmer_profile.get("mobile", "")
        elif sanitized.get("role") == "officer":
            advisory_count = self.advisories.count_documents({"officer_id": user["_id"]})

        return {
            "user": sanitized,
            "farmer_profile": farmer_profile,
            "advisory_count": advisory_count,
        }

    def update_user(self, user_id: str, data: dict[str, Any]) -> bool:
        """Update permitted user fields (`full_name`, `mobile`) without altering role or password."""
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid user ID.")
        user = self.users.find_one({"_id": to_object_id(user_id)})
        if not user:
            raise ValueError("User not found.")

        require_fields(data, ("full_name",))
        full_name = str(data["full_name"]).strip()
        raw_mobile = str(data.get("mobile") or "").strip()
        mobile = validate_mobile_number(raw_mobile) if raw_mobile else ""

        updates: dict[str, Any] = {"full_name": full_name, "updated_at": utc_now()}
        if "mobile" in data:
            updates["mobile"] = mobile

        self.users.update_one({"_id": user["_id"]}, {"$set": updates})
        return True

    def toggle_user_status(self, user_id: str) -> bool:
        """Toggle user `is_active` status while protecting the last active admin."""
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid user ID.")
        user = self.users.find_one({"_id": to_object_id(user_id)})
        if not user:
            raise ValueError("User not found.")

        currently_active = bool(user.get("is_active", True))
        if currently_active and user.get("role") == "admin":
            active_admins = self.users.count_documents({"role": "admin", "is_active": True})
            if active_admins <= 1:
                raise ValueError("Cannot deactivate the last active administrator account.")

        new_status = not currently_active
        self.users.update_one(
            {"_id": user["_id"]},
            {"$set": {"is_active": new_status, "updated_at": utc_now()}},
        )
        return new_status

    # ------------------------------------------------------------------
    # 3. Farmer Management
    # ------------------------------------------------------------------
    def list_farmers(
        self,
        search: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"role": "farmer"}
        if search and search.strip():
            escaped = re.escape(search.strip())
            matching_profiles = list(
                self.farmers.find(
                    {
                        "$or": [
                            {"village": {"$regex": escaped, "$options": "i"}},
                            {"district": {"$regex": escaped, "$options": "i"}},
                        ]
                    }
                )
            )
            profile_user_ids = [p["user_id"] for p in matching_profiles if p.get("user_id")]
            or_clauses: list[dict[str, Any]] = [
                {"full_name": {"$regex": escaped, "$options": "i"}},
                {"email": {"$regex": escaped, "$options": "i"}},
            ]
            if profile_user_ids:
                or_clauses.append({"_id": {"$in": profile_user_ids}})
            query["$or"] = or_clauses

        paged = _paginate(
            self.users, query, [("created_at", DESCENDING)], page=page, per_page=per_page
        )
        uids = [u["_id"] for u in paged["items"]]
        profile_map = (
            {str(f["user_id"]): f for f in self.farmers.find({"user_id": {"$in": uids}})}
            if uids
            else {}
        )

        combined = []
        for u in paged["items"]:
            uid_str = str(u["_id"])
            prof = profile_map.get(uid_str, {})
            combined.append(
                {
                    **sanitize_user(u),
                    "id": uid_str,
                    "mobile": prof.get("mobile", ""),
                    "village": prof.get("village", ""),
                    "district": prof.get("district", ""),
                    "state": prof.get("state", ""),
                    "land_area": prof.get("land_area", ""),
                    "land_unit": prof.get("land_unit", ""),
                }
            )
        paged["items"] = combined
        return paged

    def _resolve_farmer_user(self, identifier: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(identifier):
            return None
        oid = to_object_id(identifier)
        user = self.users.find_one({"_id": oid, "role": "farmer"})
        if user:
            return user
        farmer_doc = self.farmers.find_one({"_id": oid})
        if farmer_doc and farmer_doc.get("user_id"):
            return self.users.find_one({"_id": farmer_doc["user_id"], "role": "farmer"})
        return None

    def get_farmer_detail(self, farmer_id: str) -> Optional[dict[str, Any]]:
        user = self._resolve_farmer_user(farmer_id)
        if not user:
            return None
        uid_str = str(user["_id"])
        prof = FarmerService().get_by_user_id(user["_id"]) or {}
        farmer = {
            **sanitize_user(user),
            "id": uid_str,
            "mobile": prof.get("mobile", ""),
            "village": prof.get("village", ""),
            "district": prof.get("district", ""),
            "state": prof.get("state", ""),
            "land_area": prof.get("land_area", ""),
            "land_unit": prof.get("land_unit", ""),
        }
        crops = CropService().list_for_farmer(user["_id"])
        activities = FarmActivityService().list_for_farmer(user["_id"])
        return {
            "farmer": farmer,
            "crops": crops,
            "activities": activities,
        }

    def toggle_farmer_status(self, farmer_id: str) -> bool:
        user = self._resolve_farmer_user(farmer_id)
        if not user:
            raise ValueError("Farmer account not found.")
        return self.toggle_user_status(str(user["_id"]))

    # ------------------------------------------------------------------
    # 4. Agricultural Officer Management
    # ------------------------------------------------------------------
    def list_officers(
        self,
        search: Optional[str] = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"role": "officer"}
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"full_name": {"$regex": escaped, "$options": "i"}},
                {"email": {"$regex": escaped, "$options": "i"}},
            ]

        paged = _paginate(
            self.users, query, [("created_at", DESCENDING)], page=page, per_page=per_page
        )
        officers = []
        for u in paged["items"]:
            uid = u["_id"]
            officers.append(
                {
                    **sanitize_user(u),
                    "id": str(uid),
                    "mobile": u.get("mobile", ""),
                    "advisory_count": self.advisories.count_documents({"officer_id": uid}),
                }
            )
        paged["items"] = officers
        return paged

    def create_officer(self, creator_user_id: str, data: dict[str, Any]) -> ObjectId:
        """Create an officer account; always forces role='officer' on server side."""
        raw_mobile = str(data.get("mobile") or "").strip()
        mobile = validate_mobile_number(raw_mobile) if raw_mobile else ""

        user_id = UserService().create_staff_account(
            creator_user_id=creator_user_id,
            full_name=str(data.get("full_name", "")),
            email=str(data.get("email", "")),
            password=str(data.get("password", "")),
            confirm_password=str(data.get("confirm_password", "")),
            role="officer",
        )
        if mobile:
            self.users.update_one(
                {"_id": user_id},
                {"$set": {"mobile": mobile, "updated_at": utc_now()}},
            )
        return user_id

    def get_officer_detail(self, officer_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(officer_id):
            return None
        user = self.users.find_one({"_id": to_object_id(officer_id), "role": "officer"})
        if not user:
            return None
        officer = {**sanitize_user(user), "id": str(user["_id"]), "mobile": user.get("mobile", "")}
        advisories = [
            {**a, "id": str(a["_id"])}
            for a in self.advisories.find({"officer_id": user["_id"]}).sort(
                [("created_at", DESCENDING)]
            )
        ]
        return {"officer": officer, "advisories": advisories}

    def update_officer(self, officer_id: str, data: dict[str, Any]) -> int:
        if not is_valid_object_id(officer_id):
            raise ValueError("Invalid officer ID.")
        return UserService().update_officer_profile(officer_id, data)

    def toggle_officer_status(self, officer_id: str) -> bool:
        if not is_valid_object_id(officer_id):
            raise ValueError("Invalid officer ID.")
        user = self.users.find_one({"_id": to_object_id(officer_id), "role": "officer"})
        if not user:
            raise ValueError("Agricultural officer not found.")
        return self.toggle_user_status(str(user["_id"]))

    # ------------------------------------------------------------------
    # 5. Crop Monitoring
    # ------------------------------------------------------------------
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

        paged = _paginate(
            self.crops, query, [("created_at", DESCENDING)], page=page, per_page=per_page
        )
        user_map = _batch_user_map([c.get("farmer_id") for c in paged["items"]])
        paged["items"] = [
            {
                **c,
                "id": str(c["_id"]),
                "farmer_id_str": str(c.get("farmer_id", "")),
                "farmer_name": user_map.get(str(c.get("farmer_id")), {}).get(
                    "full_name", "Unknown Farmer"
                ),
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
        crop_formatted = {**crop, "id": str(crop["_id"])}

        farmer_user = self.users.find_one({"_id": crop.get("farmer_id")})
        farmer_prof = FarmerService().get_by_user_id(crop.get("farmer_id")) or {}
        farmer = (
            {
                **sanitize_user(farmer_user),
                "id": str(farmer_user["_id"]),
                "mobile": farmer_prof.get("mobile", ""),
                "village": farmer_prof.get("village", ""),
                "district": farmer_prof.get("district", ""),
            }
            if farmer_user
            else None
        )
        activities = [
            {**a, "id": str(a["_id"])}
            for a in self.activities.find({"crop_id": crop["_id"]}).sort(
                [("activity_date", DESCENDING)]
            )
        ]
        return {"crop": crop_formatted, "farmer": farmer, "activities": activities}

    # ------------------------------------------------------------------
    # 6. Farm Activity Monitoring
    # ------------------------------------------------------------------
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
                day_end = day_start + timedelta(days=1) - timedelta(microseconds=1)
                query["activity_date"] = {"$gte": day_start, "$lte": day_end}
            except ValueError:
                pass
        if search and search.strip():
            escaped = re.escape(search.strip())
            matching_crops = list(
                self.crops.find({"crop_name": {"$regex": escaped, "$options": "i"}})
            )
            matching_farmers = list(
                self.users.find(
                    {"role": "farmer", "full_name": {"$regex": escaped, "$options": "i"}}
                )
            )
            or_clauses: list[dict[str, Any]] = [
                {"activity_name": {"$regex": escaped, "$options": "i"}},
                {"description": {"$regex": escaped, "$options": "i"}},
            ]
            if matching_crops:
                or_clauses.append({"crop_id": {"$in": [c["_id"] for c in matching_crops]}})
            if matching_farmers:
                or_clauses.append({"farmer_id": {"$in": [f["_id"] for f in matching_farmers]}})
            query["$or"] = or_clauses

        paged = _paginate(
            self.activities,
            query,
            [("activity_date", DESCENDING), ("created_at", DESCENDING)],
            page=page,
            per_page=per_page,
        )
        user_map = _batch_user_map([a.get("farmer_id") for a in paged["items"]])
        crop_map = _batch_crop_map([a.get("crop_id") for a in paged["items"]])
        paged["items"] = [
            {
                **a,
                "id": str(a["_id"]),
                "farmer_id_str": str(a.get("farmer_id", "")),
                "farmer_name": user_map.get(str(a.get("farmer_id")), {}).get(
                    "full_name", "Unknown Farmer"
                ),
                "crop_id_str": str(a.get("crop_id", "")),
                "crop_name": crop_map.get(str(a.get("crop_id")), {}).get(
                    "crop_name", "Unknown Crop"
                ),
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
        farmer_prof = FarmerService().get_by_user_id(act.get("farmer_id")) or {}
        farmer = (
            {
                **sanitize_user(farmer_user),
                "id": str(farmer_user["_id"]),
                "mobile": farmer_prof.get("mobile", ""),
                "village": farmer_prof.get("village", ""),
                "district": farmer_prof.get("district", ""),
            }
            if farmer_user
            else None
        )
        return {
            "activity": {**act, "id": str(act["_id"])},
            "crop": {**crop, "id": str(crop["_id"])} if crop else None,
            "farmer": farmer,
        }

    # ------------------------------------------------------------------
    # 7. Advisory Management
    # ------------------------------------------------------------------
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

        paged = _paginate(
            self.advisories, query, [("created_at", DESCENDING)], page=page, per_page=per_page
        )
        officer_map = _batch_user_map([a.get("officer_id") for a in paged["items"]])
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

        payload = AdvisoryService.validate_payload(
            {**data, "officer_id": existing["officer_id"]}
        )
        if payload["status"] == "published":
            payload["published_at"] = existing.get("published_at") or utc_now()
        else:
            payload["published_at"] = None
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
        updates = {
            "status": status,
            "published_at": utc_now() if status == "published" else None,
            "updated_at": utc_now(),
        }
        self.advisories.update_one({"_id": existing["_id"]}, {"$set": updates})
        return True

    def delete_advisory(self, advisory_id: str) -> bool:
        if not is_valid_object_id(advisory_id):
            return False
        res = self.advisories.delete_one({"_id": to_object_id(advisory_id)})
        return res.deleted_count > 0

    # ------------------------------------------------------------------
    # 8. Reports & Analytics (MongoDB Aggregation)
    # ------------------------------------------------------------------
    def get_reports_data(self) -> dict[str, Any]:
        """Compute report breakdowns directly via MongoDB aggregation pipelines."""
        farmers_by_district = list(
            self.farmers.aggregate(
                [
                    {"$group": {"_id": {"$ifNull": ["$district", "Unspecified"]}, "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ]
            )
        )
        crops_by_name = list(
            self.crops.aggregate(
                [
                    {"$group": {"_id": {"$ifNull": ["$crop_name", "Unspecified"]}, "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ]
            )
        )
        crops_by_status = list(
            self.crops.aggregate(
                [
                    {"$group": {"_id": {"$ifNull": ["$status", "unknown"]}, "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ]
            )
        )
        activities_by_type = list(
            self.activities.aggregate(
                [
                    {"$group": {"_id": {"$ifNull": ["$activity_type", "other"]}, "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ]
            )
        )
        advisories_by_status = list(
            self.advisories.aggregate(
                [
                    {"$group": {"_id": {"$ifNull": ["$status", "draft"]}, "count": {"$sum": 1}}},
                    {"$sort": {"_id": 1}},
                ]
            )
        )

        def _format_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [{"label": str(r["_id"] or "Unspecified"), "count": int(r["count"])} for r in rows]

        adv_rows = _format_rows(advisories_by_status)
        adv_map = {r["label"]: r["count"] for r in adv_rows}

        return {
            "farmers_by_district": _format_rows(farmers_by_district),
            "crops_by_name": _format_rows(crops_by_name),
            "crops_by_status": _format_rows(crops_by_status),
            "activities_by_type": _format_rows(activities_by_type),
            "advisories_by_status": adv_rows,
            "advisory_published_count": adv_map.get("published", 0),
            "advisory_draft_count": adv_map.get("draft", 0),
        }

    # ------------------------------------------------------------------
    # 9. Administrator Profile
    # ------------------------------------------------------------------
    def get_admin_profile(self, user_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(user_id):
            return None
        user = self.users.find_one({"_id": to_object_id(user_id), "role": "admin"})
        if not user:
            return None
        profile = sanitize_user(user)
        profile["id"] = str(user["_id"])
        profile.setdefault("mobile", "")
        return profile

    def update_admin_profile(self, user_id: str, data: dict[str, Any]) -> bool:
        """Update permitted admin profile fields (`full_name`, `mobile`); never alters role."""
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid administrator ID.")
        user = self.users.find_one({"_id": to_object_id(user_id), "role": "admin"})
        if not user:
            raise PermissionError("Administrator profile not found.")

        require_fields(data, ("full_name",))
        full_name = str(data["full_name"]).strip()
        raw_mobile = str(data.get("mobile") or "").strip()
        mobile = validate_mobile_number(raw_mobile) if raw_mobile else ""

        self.users.update_one(
            {"_id": user["_id"]},
            {"$set": {"full_name": full_name, "mobile": mobile, "updated_at": utc_now()}},
        )
        return True
