"""Database service and validation for the MongoDB `notifications` collection."""

from typing import Any

from config.database import COLLECTION_NOTIFICATIONS
from utils.db_service import BaseCollectionService
from utils.validators import require_fields, to_object_id


class NotificationService(BaseCollectionService):
    """Data-access helpers for the `notifications` collection."""

    collection_name = COLLECTION_NOTIFICATIONS

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(data, ("user_id", "title", "message", "type"))
        return {
            "user_id": to_object_id(data["user_id"]),
            "title": str(data["title"]).strip(),
            "message": str(data["message"]).strip(),
            "type": str(data["type"]).strip(),
            "is_read": bool(data.get("is_read", False)),
        }
