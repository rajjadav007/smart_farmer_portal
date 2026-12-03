"""Centralized MongoDB connection, collection registry, and index initialization."""

import os
from typing import Any, Optional

from dotenv import load_dotenv
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import CollectionInvalid, PyMongoError

load_dotenv()

_client: Optional[MongoClient] = None

# Canonical collection names
COLLECTION_USERS = "users"
COLLECTION_FARMERS = "farmers"
COLLECTION_CROPS = "crops"
COLLECTION_FARM_ACTIVITIES = "farm_activities"
COLLECTION_ADVISORIES = "advisories"
COLLECTION_NOTIFICATIONS = "notifications"

ALL_COLLECTIONS = (
    COLLECTION_USERS,
    COLLECTION_FARMERS,
    COLLECTION_CROPS,
    COLLECTION_FARM_ACTIVITIES,
    COLLECTION_ADVISORIES,
    COLLECTION_NOTIFICATIONS,
)

# Index specifications: {collection_name: [(keys, kwargs), ...]}
COLLECTION_INDEXES: dict[str, list[tuple[list[tuple[str, int]], dict[str, Any]]]] = {
    COLLECTION_USERS: [
        ([( "email", ASCENDING)], {"unique": True, "name": "idx_users_email_unique"}),
        ([("role", ASCENDING)], {"name": "idx_users_role"}),
    ],
    COLLECTION_FARMERS: [
        ([("user_id", ASCENDING)], {"name": "idx_farmers_user_id"}),
    ],
    COLLECTION_CROPS: [
        ([("farmer_id", ASCENDING), ("status", ASCENDING)], {"name": "idx_crops_farmer_status"}),
        ([("expected_harvest_date", ASCENDING)], {"name": "idx_crops_expected_harvest"}),
    ],
    COLLECTION_FARM_ACTIVITIES: [
        ([("farmer_id", ASCENDING), ("activity_date", DESCENDING)], {"name": "idx_activities_farmer_date"}),
        ([("crop_id", ASCENDING)], {"name": "idx_activities_crop_id"}),
    ],
    COLLECTION_ADVISORIES: [
        ([("officer_id", ASCENDING), ("status", ASCENDING)], {"name": "idx_advisories_officer_status"}),
        ([("crop_name", ASCENDING), ("status", ASCENDING)], {"name": "idx_advisories_crop_status"}),
        ([("valid_from", ASCENDING), ("valid_until", ASCENDING)], {"name": "idx_advisories_validity"}),
    ],
    COLLECTION_NOTIFICATIONS: [
        ([("user_id", ASCENDING), ("is_read", ASCENDING)], {"name": "idx_notifications_user_read"}),
    ],
}


def get_client() -> MongoClient:
    """Return a shared MongoClient instance configured from environment variables."""
    global _client
    if _client is None:
        uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017/")
        _client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    return _client


def get_database() -> Database:
    """Return the configured MongoDB database instance."""
    db_name = os.getenv("MONGODB_DATABASE", "smart_farmer_db")
    return get_client()[db_name]


def get_collection(collection_name: str) -> Collection:
    """Return a PyMongo Collection handle for the given collection name."""
    return get_database()[collection_name]


def check_mongodb_health() -> tuple[bool, str]:
    """Ping MongoDB to verify connectivity. Returns (is_healthy, message)."""
    try:
        client = get_client()
        client.admin.command("ping")
        db_name = os.getenv("MONGODB_DATABASE", "smart_farmer_db")
        return True, f"Connected to MongoDB database '{db_name}'."
    except PyMongoError as exc:
        return False, f"MongoDB connection failed: {exc}"


def init_collections_and_indexes() -> dict[str, Any]:
    """
    Idempotently create required MongoDB collections and indexes.
    Does not insert sample documents or delete existing data.
    """
    db = get_database()
    db.client.admin.command("ping")

    existing = set(db.list_collection_names())
    created_collections: list[str] = []

    for name in ALL_COLLECTIONS:
        if name not in existing:
            try:
                db.create_collection(name)
                created_collections.append(name)
            except CollectionInvalid:
                pass

    created_indexes: dict[str, list[str]] = {}
    for col_name, index_specs in COLLECTION_INDEXES.items():
        col = db[col_name]
        created_indexes[col_name] = []
        for keys, kwargs in index_specs:
            idx_name = col.create_index(keys, **kwargs)
            created_indexes[col_name].append(idx_name)

    return {
        "database": db.name,
        "created_collections": created_collections,
        "indexes": created_indexes,
    }


def close_connection() -> None:
    """Close the shared MongoClient connection if open."""
    global _client
    if _client is not None:
        _client.close()
        _client = None
