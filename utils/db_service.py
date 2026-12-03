"""Reusable base service for PyMongo collection access."""

from typing import Any, Optional

from pymongo.collection import Collection

from config.database import get_collection
from utils.validators import is_valid_object_id, to_object_id, utc_now


class BaseCollectionService:
    """Thin reusable wrapper around a PyMongo collection."""

    collection_name: str = ""

    @property
    def collection(self) -> Collection:
        if not self.collection_name:
            raise ValueError("collection_name must be defined on service subclass.")
        return get_collection(self.collection_name)

    def find_by_id(self, doc_id: str | Any) -> Optional[dict[str, Any]]:
        """Find a single document by ObjectId or hex string; return None if invalid/missing."""
        if not is_valid_object_id(doc_id):
            return None
        return self.collection.find_one({"_id": to_object_id(doc_id)})

    def find_many(
        self,
        query: Optional[dict[str, Any]] = None,
        sort: Optional[list[tuple[str, int]]] = None,
        limit: int = 0,
    ) -> list[dict[str, Any]]:
        """Return matching documents with optional sort and limit."""
        cursor = self.collection.find(query or {})
        if sort:
            cursor = cursor.sort(sort)
        if limit > 0:
            cursor = cursor.limit(limit)
        return list(cursor)

    def insert_one(self, document: dict[str, Any], with_updated_at: bool = True) -> Any:
        """Insert a document with created_at (and optional updated_at) BSON timestamps."""
        now = utc_now()
        payload = {**document, "created_at": document.get("created_at", now)}
        if with_updated_at:
            payload.setdefault("updated_at", now)
        result = self.collection.insert_one(payload)
        return result.inserted_id

    def update_by_id(
        self,
        doc_id: str | Any,
        updates: dict[str, Any],
        with_updated_at: bool = True,
    ) -> int:
        """Update fields on a document by ID; return modified count (0 if invalid ID)."""
        if not is_valid_object_id(doc_id):
            return 0
        payload = dict(updates)
        if with_updated_at:
            payload["updated_at"] = utc_now()
        result = self.collection.update_one(
            {"_id": to_object_id(doc_id)}, {"$set": payload}
        )
        return result.modified_count

    def delete_by_id(self, doc_id: str | Any) -> int:
        """Delete a document by ID; return deleted count (0 if invalid ID)."""
        if not is_valid_object_id(doc_id):
            return 0
        result = self.collection.delete_one({"_id": to_object_id(doc_id)})
        return result.deleted_count
