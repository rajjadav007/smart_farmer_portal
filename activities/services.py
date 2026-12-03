"""Database service and ownership-safe CRUD for `farm_activities`."""

from typing import Any, Optional

from bson import ObjectId
from pymongo import DESCENDING

from config.database import COLLECTION_FARM_ACTIVITIES
from crops.services import CropService
from utils.db_service import BaseCollectionService
from utils.validators import (
    is_valid_object_id,
    require_fields,
    to_bson_datetime,
    to_object_id,
    utc_now,
    validate_enum,
)

ACTIVITY_TYPES = ("irrigation", "fertilizer", "pesticide", "weed_removal", "other")


def _format_activity(doc: dict[str, Any], crop_map: Optional[dict[str, str]] = None) -> dict[str, Any]:
    formatted = dict(doc)
    formatted["id"] = str(doc["_id"])
    crop_id_str = str(doc["crop_id"])
    formatted["crop_id_str"] = crop_id_str
    if crop_map is not None:
        formatted["crop_name"] = crop_map.get(crop_id_str, "Unknown Crop")
    return formatted


class FarmActivityService(BaseCollectionService):
    """Data-access and ownership-checked CRUD helpers for `farm_activities`."""

    collection_name = COLLECTION_FARM_ACTIVITIES

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(
            data, ("farmer_id", "crop_id", "activity_type", "activity_name", "activity_date")
        )
        quantity_raw = data.get("quantity")
        if quantity_raw is not None and str(quantity_raw).strip() != "":
            try:
                quantity = float(quantity_raw)
            except (TypeError, ValueError) as exc:
                raise ValueError("quantity must be a valid number.") from exc
            if quantity < 0:
                raise ValueError("quantity cannot be negative.")
        else:
            quantity = None

        return {
            "farmer_id": to_object_id(data["farmer_id"]),
            "crop_id": to_object_id(data["crop_id"]),
            "activity_type": validate_enum(
                str(data["activity_type"]).strip().lower(), ACTIVITY_TYPES, "activity_type"
            ),
            "activity_name": str(data["activity_name"]).strip(),
            "activity_date": to_bson_datetime(data["activity_date"]),
            "description": str(data.get("description", "")).strip(),
            "quantity": quantity,
            "quantity_unit": (
                str(data["quantity_unit"]).strip() if data.get("quantity_unit") else None
            ),
            "product_details": (
                str(data["product_details"]).strip() if data.get("product_details") else None
            ),
        }

    def list_for_farmer(self, farmer_id: Any, limit: int = 0) -> list[dict[str, Any]]:
        """Return activities owned by farmer_id, newest first, with crop names."""
        if not is_valid_object_id(farmer_id):
            return []
        crops = CropService().list_for_farmer(farmer_id)
        crop_map = {c["id"]: f"{c['crop_name']} ({c['variety']})" for c in crops}
        docs = self.find_many(
            query={"farmer_id": to_object_id(farmer_id)},
            sort=[("activity_date", DESCENDING), ("created_at", DESCENDING)],
            limit=limit,
        )
        return [_format_activity(d, crop_map) for d in docs]

    def get_for_farmer(self, activity_id: Any, farmer_id: Any) -> Optional[dict[str, Any]]:
        """Return a single activity only if owned by farmer_id."""
        if not is_valid_object_id(activity_id) or not is_valid_object_id(farmer_id):
            return None
        doc = self.collection.find_one(
            {"_id": to_object_id(activity_id), "farmer_id": to_object_id(farmer_id)}
        )
        if not doc:
            return None
        crop = CropService().get_for_farmer(doc["crop_id"], farmer_id)
        crop_map = {crop["id"]: f"{crop['crop_name']} ({crop['variety']})"} if crop else {}
        return _format_activity(doc, crop_map)

    def create_for_farmer(self, farmer_id: Any, data: dict[str, Any]) -> ObjectId:
        """Create activity after verifying both farmer_id and crop_id ownership."""
        crop = CropService().get_for_farmer(data.get("crop_id"), farmer_id)
        if not crop:
            raise ValueError("Selected crop does not exist or does not belong to you.")
        payload = self.validate_payload({**data, "farmer_id": farmer_id})
        return self.insert_one(payload)

    def update_for_farmer(
        self, activity_id: Any, farmer_id: Any, data: dict[str, Any]
    ) -> bool:
        """Update activity after verifying ownership of both activity and selected crop."""
        if not self.get_for_farmer(activity_id, farmer_id):
            return False
        crop = CropService().get_for_farmer(data.get("crop_id"), farmer_id)
        if not crop:
            raise ValueError("Selected crop does not exist or does not belong to you.")
        payload = self.validate_payload({**data, "farmer_id": farmer_id})
        payload["updated_at"] = utc_now()
        self.collection.update_one(
            {"_id": to_object_id(activity_id), "farmer_id": to_object_id(farmer_id)},
            {"$set": payload},
        )
        return True

    def delete_for_farmer(self, activity_id: Any, farmer_id: Any) -> bool:
        """Delete activity only if owned by farmer_id."""
        if not is_valid_object_id(activity_id) or not is_valid_object_id(farmer_id):
            return False
        result = self.collection.delete_one(
            {"_id": to_object_id(activity_id), "farmer_id": to_object_id(farmer_id)}
        )
        return result.deleted_count > 0

    def count_for_farmer(self, farmer_id: Any) -> int:
        """Return total number of activities for farmer_id."""
        if not is_valid_object_id(farmer_id):
            return 0
        return self.collection.count_documents({"farmer_id": to_object_id(farmer_id)})
