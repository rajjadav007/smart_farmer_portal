"""Unit tests for MongoDB validators, BSON types, and collection service schemas."""

from datetime import datetime, timezone
import unittest

from bson import ObjectId

from accounts.services import UserService
from activities.services import FarmActivityService
from advisories.services import AdvisoryService
from config.database import close_connection, get_client, get_database
from crops.services import CropService
from farmers.services import FarmerService
from notifications.services import NotificationService
from utils.validators import (
    is_valid_object_id,
    normalize_email,
    to_bson_datetime,
    to_object_id,
    validate_date_order,
)


class DatabaseArchitectureTests(unittest.TestCase):
    def tearDown(self) -> None:
        close_connection()

    def test_client_singleton_and_database_selection(self) -> None:
        client1 = get_client()
        client2 = get_client()
        self.assertIs(client1, client2)
        db = get_database()
        self.assertEqual(db.name, "smart_farmer_db")

    def test_object_id_handling(self) -> None:
        oid = ObjectId()
        self.assertTrue(is_valid_object_id(oid))
        self.assertTrue(is_valid_object_id(str(oid)))
        self.assertFalse(is_valid_object_id("not-an-object-id"))
        self.assertEqual(to_object_id(str(oid)), oid)
        with self.assertRaises(ValueError):
            to_object_id("bad-id")

    def test_bson_date_and_order_validation(self) -> None:
        dt = to_bson_datetime("2026-06-01")
        self.assertIsInstance(dt, datetime)
        self.assertEqual(dt.tzinfo, timezone.utc)
        later = to_bson_datetime("2026-09-01")
        validate_date_order(dt, later)
        with self.assertRaises(ValueError):
            validate_date_order(later, dt)

    def test_email_normalization(self) -> None:
        self.assertEqual(normalize_email("  Farmer@Example.COM "), "farmer@example.com")
        with self.assertRaises(ValueError):
            normalize_email("invalid-email")

    def test_service_payload_validation(self) -> None:
        uid = str(ObjectId())
        cid = str(ObjectId())

        user = UserService.validate_payload(
            {
                "full_name": "Asha Devi",
                "email": "ASHA@Example.com",
                "password_hash": "pbkdf2_sha256$...",
                "role": "farmer",
            }
        )
        self.assertEqual(user["email"], "asha@example.com")
        self.assertTrue(user["is_active"])

        farmer = FarmerService.validate_payload(
            {
                "user_id": uid,
                "mobile": "9876543210",
                "village": "Rampur",
                "district": "Lucknow",
                "state": "UP",
                "land_area": 2.5,
                "land_unit": "acre",
            }
        )
        self.assertIsInstance(farmer["user_id"], ObjectId)

        crop = CropService.validate_payload(
            {
                "farmer_id": uid,
                "crop_name": "Wheat",
                "variety": "HD-2967",
                "cultivated_area": 1.5,
                "area_unit": "acre",
                "season": "Rabi",
                "sowing_date": "2026-11-01",
                "expected_harvest_date": "2027-04-01",
                "status": "growing",
            }
        )
        self.assertEqual(crop["sowing_date"].tzinfo, timezone.utc)

        activity = FarmActivityService.validate_payload(
            {
                "farmer_id": uid,
                "crop_id": cid,
                "activity_type": "irrigation",
                "activity_name": "First Irrigation",
                "activity_date": "2026-11-20",
            }
        )
        self.assertIsInstance(activity["crop_id"], ObjectId)

        advisory = AdvisoryService.validate_payload(
            {
                "officer_id": uid,
                "title": "Wheat Rust Alert",
                "crop_name": "Wheat",
                "season": "Rabi",
                "growth_stage": "Tillering",
                "recommendations": "Monitor leaves.",
                "precautions": "Avoid over-irrigation.",
                "valid_from": "2026-12-01",
                "valid_until": "2026-12-31",
                "status": "published",
            }
        )
        self.assertEqual(advisory["status"], "published")

        notif = NotificationService.validate_payload(
            {
                "user_id": uid,
                "title": "New Advisory",
                "message": "Check Wheat Rust Alert.",
                "type": "advisory",
            }
        )
        self.assertFalse(notif["is_read"])
