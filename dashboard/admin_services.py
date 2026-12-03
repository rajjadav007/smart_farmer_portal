"""Administrator database services for dashboard summary and account management."""

import re
from typing import Any, Optional

from bson import ObjectId
from pymongo import DESCENDING

from accounts.services import USER_ROLES, UserService, sanitize_user, validate_mobile_number
from activities.services import FarmActivityService
from config.database import (
    COLLECTION_ADVISORIES,
    COLLECTION_CROPS,
    COLLECTION_FARM_ACTIVITIES,
    COLLECTION_FARMERS,
    COLLECTION_USERS,
    get_collection,
)
from crops.services import CropService
from dashboard.admin_monitoring import (
    DEFAULT_PER_PAGE,
    AdminMonitoringMixin,
    merge_farmer_doc,
    paginate_query,
)
from farmers.services import FarmerService
from utils.validators import is_valid_object_id, require_fields, to_object_id, utc_now


class AdminService(AdminMonitoringMixin):
    """Centralized administrator operations across all MongoDB collections."""

    def __init__(self) -> None:
        self.users = get_collection(COLLECTION_USERS)
        self.farmers = get_collection(COLLECTION_FARMERS)
        self.crops = get_collection(COLLECTION_CROPS)
        self.activities = get_collection(COLLECTION_FARM_ACTIVITIES)
        self.advisories = get_collection(COLLECTION_ADVISORIES)

    def _farmer_profile_map(self, user_ids: list[ObjectId]) -> dict[str, dict[str, Any]]:
        if not user_ids:
            return {}
        return {str(f["user_id"]): f for f in self.farmers.find({"user_id": {"$in": user_ids}})}

    def _update_name_and_mobile(self, user_id: ObjectId, data: dict[str, Any], include_empty_mobile: bool = False) -> None:
        require_fields(data, ("full_name",))
        raw_mobile = str(data.get("mobile") or "").strip()
        mobile = validate_mobile_number(raw_mobile) if raw_mobile else ""
        updates: dict[str, Any] = {"full_name": str(data["full_name"]).strip(), "updated_at": utc_now()}
        if include_empty_mobile or "mobile" in data:
            updates["mobile"] = mobile
        self.users.update_one({"_id": user_id}, {"$set": updates})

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

        recent_farmer_users = list(
            self.users.find({"role": "farmer"}).sort([("created_at", DESCENDING)]).limit(5)
        )
        profile_map = self._farmer_profile_map([u["_id"] for u in recent_farmer_users])
        recent_farmers = [merge_farmer_doc(u, profile_map.get(str(u["_id"]))) for u in recent_farmer_users]

        recent_crop_docs = list(self.crops.find({}).sort([("created_at", DESCENDING)]).limit(5))
        crop_user_map = self._batch_map(self.users, [c.get("farmer_id") for c in recent_crop_docs], sanitize=True)
        recent_crops = [
            {
                **c,
                "id": str(c["_id"]),
                "farmer_name": crop_user_map.get(str(c.get("farmer_id")), {}).get("full_name", "Unknown Farmer"),
            }
            for c in recent_crop_docs
        ]

        recent_act_docs = list(
            self.activities.find({}).sort([("activity_date", DESCENDING), ("created_at", DESCENDING)]).limit(5)
        )
        act_user_map = self._batch_map(self.users, [a.get("farmer_id") for a in recent_act_docs], sanitize=True)
        act_crop_map = self._batch_map(self.crops, [a.get("crop_id") for a in recent_act_docs])
        recent_activities = [
            {
                **a,
                "id": str(a["_id"]),
                "farmer_name": act_user_map.get(str(a.get("farmer_id")), {}).get("full_name", "Unknown Farmer"),
                "crop_name": act_crop_map.get(str(a.get("crop_id")), {}).get("crop_name", "Unknown Crop"),
            }
            for a in recent_act_docs
        ]

        recent_adv_docs = list(self.advisories.find({}).sort([("created_at", DESCENDING)]).limit(5))
        adv_user_map = self._batch_map(self.users, [a.get("officer_id") for a in recent_adv_docs], sanitize=True)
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
        paged = paginate_query(self.users, query, [("created_at", DESCENDING)], page, per_page)
        paged["items"] = [{**sanitize_user(u), "id": str(u["_id"])} for u in paged["items"]]
        return paged

    def get_user_detail(self, user_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(user_id):
            return None
        user = self.users.find_one({"_id": to_object_id(user_id)})
        if not user:
            return None
        sanitized = {**sanitize_user(user), "id": str(user["_id"]), "mobile": user.get("mobile", "")}
        farmer_profile = None
        advisory_count = 0
        if sanitized.get("role") == "farmer":
            farmer_profile = FarmerService().get_by_user_id(user["_id"])
            if farmer_profile and not sanitized["mobile"]:
                sanitized["mobile"] = farmer_profile.get("mobile", "")
        elif sanitized.get("role") == "officer":
            advisory_count = self.advisories.count_documents({"officer_id": user["_id"]})
        return {"user": sanitized, "farmer_profile": farmer_profile, "advisory_count": advisory_count}

    def update_user(self, user_id: str, data: dict[str, Any]) -> bool:
        """Update permitted user fields (`full_name`, `mobile`) without altering role or password."""
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid user ID.")
        user = self.users.find_one({"_id": to_object_id(user_id)})
        if not user:
            raise ValueError("User not found.")
        self._update_name_and_mobile(user["_id"], data)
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
            if self.users.count_documents({"role": "admin", "is_active": True}) <= 1:
                raise ValueError("Cannot deactivate the last active administrator account.")
        new_status = not currently_active
        self.users.update_one(
            {"_id": user["_id"]}, {"$set": {"is_active": new_status, "updated_at": utc_now()}}
        )
        return new_status

    # ------------------------------------------------------------------
    # 3. Farmer Management
    # ------------------------------------------------------------------
    def list_farmers(
        self, search: Optional[str] = None, page: int = 1, per_page: int = DEFAULT_PER_PAGE
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"role": "farmer"}
        if search and search.strip():
            escaped = re.escape(search.strip())
            matching_profiles = self.farmers.find(
                {
                    "$or": [
                        {"village": {"$regex": escaped, "$options": "i"}},
                        {"district": {"$regex": escaped, "$options": "i"}},
                    ]
                }
            )
            profile_user_ids = [p["user_id"] for p in matching_profiles if p.get("user_id")]
            or_clauses: list[dict[str, Any]] = [
                {"full_name": {"$regex": escaped, "$options": "i"}},
                {"email": {"$regex": escaped, "$options": "i"}},
            ]
            if profile_user_ids:
                or_clauses.append({"_id": {"$in": profile_user_ids}})
            query["$or"] = or_clauses

        paged = paginate_query(self.users, query, [("created_at", DESCENDING)], page, per_page)
        profile_map = self._farmer_profile_map([u["_id"] for u in paged["items"]])
        paged["items"] = [merge_farmer_doc(u, profile_map.get(str(u["_id"]))) for u in paged["items"]]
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
        prof = FarmerService().get_by_user_id(user["_id"])
        return {
            "farmer": merge_farmer_doc(user, prof),
            "crops": CropService().list_for_farmer(user["_id"]),
            "activities": FarmActivityService().list_for_farmer(user["_id"]),
        }

    def toggle_farmer_status(self, farmer_id: str) -> bool:
        user = self._resolve_farmer_user(farmer_id)
        if not user:
            raise ValueError("Farmer account not found.")
        return self.toggle_user_status(str(user["_id"]))

    # ------------------------------------------------------------------
    # 4. Agricultural Officer & Admin Profile Management
    # ------------------------------------------------------------------
    def list_officers(
        self, search: Optional[str] = None, page: int = 1, per_page: int = DEFAULT_PER_PAGE
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"role": "officer"}
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"full_name": {"$regex": escaped, "$options": "i"}},
                {"email": {"$regex": escaped, "$options": "i"}},
            ]
        paged = paginate_query(self.users, query, [("created_at", DESCENDING)], page, per_page)
        paged["items"] = [
            {
                **sanitize_user(u),
                "id": str(u["_id"]),
                "mobile": u.get("mobile", ""),
                "advisory_count": self.advisories.count_documents({"officer_id": u["_id"]}),
            }
            for u in paged["items"]
        ]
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
                {"_id": user_id}, {"$set": {"mobile": mobile, "updated_at": utc_now()}}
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
            for a in self.advisories.find({"officer_id": user["_id"]}).sort([("created_at", DESCENDING)])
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

    def get_admin_profile(self, user_id: str) -> Optional[dict[str, Any]]:
        if not is_valid_object_id(user_id):
            return None
        user = self.users.find_one({"_id": to_object_id(user_id), "role": "admin"})
        if not user:
            return None
        return {**sanitize_user(user), "id": str(user["_id"]), "mobile": user.get("mobile", "")}

    def update_admin_profile(self, user_id: str, data: dict[str, Any]) -> bool:
        """Update permitted admin profile fields (`full_name`, `mobile`); never alters role."""
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid administrator ID.")
        user = self.users.find_one({"_id": to_object_id(user_id), "role": "admin"})
        if not user:
            raise PermissionError("Administrator profile not found.")
        self._update_name_and_mobile(user["_id"], data, include_empty_mobile=True)
        return True
