"""Database service, image validation, and ownership-safe CRUD for `crops`."""

import os
import uuid
from typing import Any, Optional

from bson import ObjectId
from django.core.files.storage import default_storage
from pymongo import DESCENDING

from config.database import COLLECTION_CROPS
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

AREA_UNITS = ("acre", "hectare")
CROP_STATUSES = ("planned", "growing", "near_harvest", "harvested", "failed")
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def save_crop_image(uploaded_file) -> str:
    """Validate and save an uploaded crop image via Django storage; return relative path."""
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Crop image must be a JPG, PNG, or WEBP file.")
    content_type = getattr(uploaded_file, "content_type", None)
    if content_type and content_type.lower() not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise ValueError("Crop image must be a valid JPG, PNG, or WEBP image.")
    if uploaded_file.size > MAX_IMAGE_SIZE_BYTES:
        raise ValueError("Crop image size must not exceed 5 MB.")
    filename = f"crops/{uuid.uuid4().hex}{ext}"
    return default_storage.save(filename, uploaded_file)


def _format_crop(doc: dict[str, Any]) -> dict[str, Any]:
    formatted = dict(doc)
    formatted["id"] = str(doc["_id"])
    return formatted


class CropService(BaseCollectionService):
    """Data-access and ownership-checked CRUD helpers for the `crops` collection."""

    collection_name = COLLECTION_CROPS

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(
            data,
            (
                "farmer_id",
                "crop_name",
                "variety",
                "cultivated_area",
                "area_unit",
                "season",
                "sowing_date",
                "expected_harvest_date",
                "status",
            ),
        )
        try:
            cultivated_area = float(data["cultivated_area"])
        except (TypeError, ValueError) as exc:
            raise ValueError("cultivated_area must be a valid number.") from exc
        if cultivated_area <= 0:
            raise ValueError("cultivated_area must be greater than 0.")
        sowing_date = to_bson_datetime(data["sowing_date"])
        expected_harvest_date = to_bson_datetime(data["expected_harvest_date"])
        validate_date_order(
            sowing_date, expected_harvest_date, "sowing_date", "expected_harvest_date"
        )
        actual_raw = data.get("actual_harvest_date")
        actual_harvest_date = to_bson_datetime(actual_raw) if actual_raw else None
        if actual_harvest_date is not None:
            validate_date_order(
                sowing_date, actual_harvest_date, "sowing_date", "actual_harvest_date"
            )
        return {
            "farmer_id": to_object_id(data["farmer_id"]),
            "crop_name": str(data["crop_name"]).strip(),
            "variety": str(data["variety"]).strip(),
            "cultivated_area": cultivated_area,
            "area_unit": validate_enum(str(data["area_unit"]).strip().lower(), AREA_UNITS, "area_unit"),
            "season": str(data["season"]).strip(),
            "sowing_date": sowing_date,
            "expected_harvest_date": expected_harvest_date,
            "actual_harvest_date": actual_harvest_date,
            "status": validate_enum(str(data["status"]).strip().lower(), CROP_STATUSES, "status"),
            "description": str(data.get("description", "")).strip(),
            "image": str(data["image"]).strip() if data.get("image") else None,
        }

    def list_for_farmer(self, farmer_id: Any, limit: int = 0) -> list[dict[str, Any]]:
        """Return crops owned by farmer_id, newest first."""
        if not is_valid_object_id(farmer_id):
            return []
        docs = self.find_many(
            query={"farmer_id": to_object_id(farmer_id)},
            sort=[("created_at", DESCENDING)],
            limit=limit,
        )
        return [_format_crop(d) for d in docs]

    def get_for_farmer(self, crop_id: Any, farmer_id: Any) -> Optional[dict[str, Any]]:
        """Return a single crop only if it belongs to farmer_id."""
        if not is_valid_object_id(crop_id) or not is_valid_object_id(farmer_id):
            return None
        doc = self.collection.find_one(
            {"_id": to_object_id(crop_id), "farmer_id": to_object_id(farmer_id)}
        )
        return _format_crop(doc) if doc else None

    def create_for_farmer(self, farmer_id: Any, data: dict[str, Any]) -> ObjectId:
        """Validate and insert a new crop owned by farmer_id."""
        payload = self.validate_payload({**data, "farmer_id": farmer_id})
        return self.insert_one(payload)

    def update_for_farmer(
        self, crop_id: Any, farmer_id: Any, data: dict[str, Any]
    ) -> bool:
        """Update an existing crop only if owned by farmer_id."""
        existing = self.get_for_farmer(crop_id, farmer_id)
        if not existing:
            return False
        image_path = data.get("image") if data.get("image") is not None else existing.get("image")
        payload = self.validate_payload(
            {**data, "farmer_id": farmer_id, "image": image_path}
        )
        payload["updated_at"] = utc_now()
        self.collection.update_one(
            {"_id": to_object_id(crop_id), "farmer_id": to_object_id(farmer_id)},
            {"$set": payload},
        )
        return True

    def delete_for_farmer(self, crop_id: Any, farmer_id: Any) -> bool:
        """Delete a crop only if owned by farmer_id."""
        if not is_valid_object_id(crop_id) or not is_valid_object_id(farmer_id):
            return False
        result = self.collection.delete_one(
            {"_id": to_object_id(crop_id), "farmer_id": to_object_id(farmer_id)}
        )
        return result.deleted_count > 0

    def get_dashboard_stats(self, farmer_id: Any) -> dict[str, Any]:
        """Compute total crop count and total cultivated area (normalized to acres if mixed)."""
        crops = self.list_for_farmer(farmer_id)
        total_crops = len(crops)
        if not crops:
            return {"total_crops": 0, "total_area": 0.0, "area_unit": "acre"}

        units = {c.get("area_unit", "acre") for c in crops}
        if len(units) == 1:
            unit = next(iter(units))
            total_area = round(sum(float(c.get("cultivated_area", 0)) for c in crops), 2)
            return {"total_crops": total_crops, "total_area": total_area, "area_unit": unit}

        # Mixed units: convert hectares to acres (1 ha = 2.47105 ac)
        total_acres = sum(
            float(c.get("cultivated_area", 0)) * (2.47105 if c.get("area_unit") == "hectare" else 1.0)
            for c in crops
        )
        return {"total_crops": total_crops, "total_area": round(total_acres, 2), "area_unit": "acre"}
