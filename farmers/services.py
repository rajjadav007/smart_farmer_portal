"""Database service and validation for the MongoDB `farmers` collection."""

from typing import Any, Optional

from config.database import COLLECTION_FARMERS
from utils.db_service import BaseCollectionService
from utils.validators import is_valid_object_id, require_fields, to_object_id, utc_now, validate_enum

LAND_UNITS = ("acre", "hectare")


class FarmerService(BaseCollectionService):
    """Data-access helpers for the `farmers` collection."""

    collection_name = COLLECTION_FARMERS

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(
            data,
            ("user_id", "mobile", "village", "district", "state", "land_area", "land_unit"),
        )
        land_area = float(data["land_area"])
        if land_area <= 0:
            raise ValueError("land_area must be greater than 0.")
        return {
            "user_id": to_object_id(data["user_id"]),
            "mobile": str(data["mobile"]).strip(),
            "village": str(data["village"]).strip(),
            "district": str(data["district"]).strip(),
            "state": str(data["state"]).strip(),
            "land_area": land_area,
            "land_unit": validate_enum(data["land_unit"], LAND_UNITS, "land_unit"),
        }

    def get_by_user_id(self, user_id: Any) -> Optional[dict[str, Any]]:
        """Fetch farmer profile document by user_id."""
        if not is_valid_object_id(user_id):
            return None
        doc = self.collection.find_one({"user_id": to_object_id(user_id)})
        if doc:
            doc["id"] = str(doc["_id"])
        return doc

    def get_full_profile(self, user_id: Any) -> Optional[dict[str, Any]]:
        """Combine sanitized user account info and farmer profile for display/edit."""
        from accounts.services import UserService

        user = UserService().find_by_id(user_id)
        if not user:
            return None
        farmer = self.get_by_user_id(user_id) or {}
        return {
            "user_id": str(user["_id"]),
            "full_name": user.get("full_name", ""),
            "email": user.get("email", ""),
            "role": user.get("role", "farmer"),
            "mobile": farmer.get("mobile", ""),
            "village": farmer.get("village", ""),
            "district": farmer.get("district", ""),
            "state": farmer.get("state", ""),
            "land_area": farmer.get("land_area", ""),
            "land_unit": farmer.get("land_unit", "acre"),
        }

    def update_profile(self, user_id: Any, data: dict[str, Any]) -> None:
        """
        Validate and update a farmer's own profile in `users` and `farmers`.
        Never modifies role, is_active, email, or user_id.
        """
        if not is_valid_object_id(user_id):
            raise ValueError("Invalid user identifier.")
        from accounts.services import UserService, validate_mobile_number

        user_oid = to_object_id(user_id)

        require_fields(
            data,
            ("full_name", "mobile", "village", "district", "state", "land_area", "land_unit"),
        )
        full_name = str(data["full_name"]).strip()
        mobile = validate_mobile_number(str(data["mobile"]))
        land_unit = str(data["land_unit"]).strip().lower()
        try:
            land_area = float(data["land_area"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Total land area must be a valid number.") from exc

        validated_farmer = self.validate_payload(
            {
                "user_id": user_oid,
                "mobile": mobile,
                "village": data["village"],
                "district": data["district"],
                "state": data["state"],
                "land_area": land_area,
                "land_unit": land_unit,
            }
        )
        # Remove user_id from $set payload so it is never overwritten
        farmer_updates = {k: v for k, v in validated_farmer.items() if k != "user_id"}
        farmer_updates["updated_at"] = utc_now()

        UserService().update_by_id(user_oid, {"full_name": full_name})

        existing = self.collection.find_one({"user_id": user_oid})
        if existing:
            self.collection.update_one({"user_id": user_oid}, {"$set": farmer_updates})
        else:
            self.insert_one(validated_farmer)
