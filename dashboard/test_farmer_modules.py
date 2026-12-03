"""Comprehensive tests for the Farmer Dashboard, Profile, Crops, Activities, and Advisories."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from bson import ObjectId
from django.contrib.auth.hashers import make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase
from pymongo.errors import DuplicateKeyError


class MockCursor:
    """Minimal PyMongo cursor mock supporting sort, limit, and list conversion."""

    def __init__(self, docs: list[dict]) -> None:
        self._docs = list(docs)

    def sort(self, key_or_list, direction=None):
        if isinstance(key_or_list, list):
            for field, order in reversed(key_or_list):
                self._docs.sort(
                    key=lambda d: d.get(field) or datetime.min.replace(tzinfo=timezone.utc),
                    reverse=(order == -1),
                )
        return self

    def limit(self, count: int):
        if count > 0:
            self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(dict(d) for d in self._docs)


class InMemoryCollection:
    """In-memory PyMongo collection mock supporting comparison operators and counts."""

    def __init__(self, unique_fields: tuple[str, ...] = ()) -> None:
        self.docs: list[dict] = []
        self.unique_fields = unique_fields

    def _matches(self, doc: dict, query: dict) -> bool:
        for key, cond in query.items():
            val = doc.get(key)
            if isinstance(cond, dict):
                if "$lte" in cond and (val is None or val > cond["$lte"]):
                    return False
                if "$gte" in cond and (val is None or val < cond["$gte"]):
                    return False
            elif val != cond:
                return False
        return True

    def find(self, query: dict | None = None):
        q = query or {}
        return MockCursor([d for d in self.docs if self._matches(d, q)])

    def find_one(self, query: dict):
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    def count_documents(self, query: dict) -> int:
        return sum(1 for d in self.docs if self._matches(d, query))

    def insert_one(self, document: dict):
        for field in self.unique_fields:
            val = document.get(field)
            if val is not None and any(d.get(field) == val for d in self.docs):
                raise DuplicateKeyError(f"Duplicate key for {field}")
        stored = dict(document)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)
        return SimpleNamespace(inserted_id=stored["_id"])

    def update_one(self, query: dict, update: dict):
        for doc in self.docs:
            if self._matches(doc, query):
                if "$set" in update:
                    doc.update(update["$set"])
                return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)

    def delete_one(self, query: dict):
        for idx, doc in enumerate(self.docs):
            if self._matches(doc, query):
                self.docs.pop(idx)
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


class FarmerModulesTests(SimpleTestCase):
    """Test suite covering all 16 farmer dashboard and module requirements."""

    def setUp(self) -> None:
        self.collections = {
            "users": InMemoryCollection(unique_fields=("email",)),
            "farmers": InMemoryCollection(),
            "crops": InMemoryCollection(),
            "farm_activities": InMemoryCollection(),
            "advisories": InMemoryCollection(),
        }
        self.patcher = patch(
            "utils.db_service.get_collection",
            side_effect=lambda name: self.collections[name],
        )
        self.patcher.start()

        self.farmer1 = self._create_user("kiran@example.com", "Pass1234", "farmer", "Kiran Kumar")
        self.farmer1_profile_id = self.collections["farmers"].insert_one(
            {
                "user_id": self.farmer1["_id"],
                "mobile": "9876543210",
                "village": "Hassan",
                "district": "Hassan",
                "state": "Karnataka",
                "land_area": 5.0,
                "land_unit": "acre",
            }
        ).inserted_id

        self.farmer2 = self._create_user("sita@example.com", "Pass1234", "farmer", "Sita Devi")
        self.officer = self._create_user("officer@example.com", "Pass1234", "officer", "Officer Rao")
        self.admin = self._create_user("admin@example.com", "Pass1234", "admin", "Portal Admin")

        self.client = Client()

    def tearDown(self) -> None:
        self.patcher.stop()

    def _create_user(self, email: str, password: str, role: str, full_name: str) -> dict:
        doc = {
            "_id": ObjectId(),
            "full_name": full_name,
            "email": email,
            "password_hash": make_password(password),
            "role": role,
            "is_active": True,
        }
        self.collections["users"].docs.append(doc)
        return doc

    def _login(self, email: str, password: str = "Pass1234") -> None:
        self.client.post("/login/", {"email": email, "password": password})

    def _seed_crop(self, farmer_id: ObjectId, name: str = "Ragi", area: float = 2.5) -> ObjectId:
        now = datetime.now(timezone.utc)
        return self.collections["crops"].insert_one(
            {
                "farmer_id": farmer_id,
                "crop_name": name,
                "variety": "GPU-28",
                "cultivated_area": area,
                "area_unit": "acre",
                "season": "Kharif",
                "sowing_date": now - timedelta(days=20),
                "expected_harvest_date": now + timedelta(days=90),
                "actual_harvest_date": None,
                "status": "growing",
                "description": "Healthy crop",
                "image": None,
                "created_at": now,
                "updated_at": now,
            }
        ).inserted_id

    def _seed_advisory(self, status: str = "published", valid_days_offset: int = 10) -> ObjectId:
        now = datetime.now(timezone.utc)
        return self.collections["advisories"].insert_one(
            {
                "officer_id": self.officer["_id"],
                "title": f"Advisory ({status})",
                "crop_name": "Ragi",
                "crop_variety": "GPU-28",
                "season": "Kharif",
                "growth_stage": "Vegetative",
                "recommendations": "Apply balanced NPK.",
                "precautions": "Avoid waterlogging.",
                "valid_from": now - timedelta(days=5),
                "valid_until": now + timedelta(days=valid_days_offset),
                "status": status,
            }
        ).inserted_id

    def test_1_and_2_dashboard_loads_with_real_summary_counts(self) -> None:
        crop_id = self._seed_crop(self.farmer1["_id"], "Ragi", 3.25)
        self.collections["farm_activities"].insert_one(
            {
                "farmer_id": self.farmer1["_id"],
                "crop_id": crop_id,
                "activity_type": "irrigation",
                "activity_name": "Drip Irrigation",
                "activity_date": datetime.now(timezone.utc),
            }
        )
        self._seed_advisory(status="published", valid_days_offset=10)
        self._seed_advisory(status="draft", valid_days_offset=10)

        self._login("kiran@example.com")
        response = self.client.get("/farmer/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Welcome, Kiran Kumar!")
        self.assertEqual(response.context["total_crops"], 1)
        self.assertEqual(response.context["total_activities"], 1)
        self.assertEqual(response.context["total_cultivated_area"], 3.25)
        self.assertEqual(response.context["total_advisories"], 1)

    def test_3_and_4_profile_view_and_edit_own_only(self) -> None:
        self._login("kiran@example.com")
        res = self.client.get("/farmer/profile/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Hassan")
        self.assertContains(res, "9876543210")

        edit_res = self.client.post(
            "/farmer/profile/edit/",
            {
                "full_name": "Kiran K",
                "mobile": "9988776655",
                "village": "Belur",
                "district": "Hassan",
                "state": "Karnataka",
                "land_area": "6.5",
                "land_unit": "hectare",
                "role": "admin",  # Attempted privilege escalation must be ignored
                "is_active": "false",
            },
        )
        self.assertRedirects(edit_res, "/farmer/profile/", fetch_redirect_response=False)
        updated_user = self.collections["users"].find_one({"_id": self.farmer1["_id"]})
        updated_farmer = self.collections["farmers"].find_one({"user_id": self.farmer1["_id"]})
        self.assertEqual(updated_user["full_name"], "Kiran K")
        self.assertEqual(updated_user["role"], "farmer")
        self.assertTrue(updated_user["is_active"])
        self.assertEqual(updated_farmer["village"], "Belur")
        self.assertEqual(updated_farmer["land_unit"], "hectare")

    def test_5_to_8_crop_crud_and_validation(self) -> None:
        self._login("kiran@example.com")

        # Invalid date order rejected
        bad_res = self.client.post(
            "/farmer/crops/add/",
            {
                "crop_name": "Paddy",
                "variety": "IR-64",
                "cultivated_area": "2.0",
                "area_unit": "acre",
                "season": "Kharif",
                "sowing_date": "2026-07-10",
                "expected_harvest_date": "2026-06-01",
                "status": "growing",
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertEqual(len(self.collections["crops"].docs), 0)

        # Valid add with mock image save
        img = SimpleUploadedFile("paddy.jpg", b"fake-jpeg-bytes", content_type="image/jpeg")
        with patch("crops.services.default_storage.save", return_value="crops/test.jpg"):
            add_res = self.client.post(
                "/farmer/crops/add/",
                {
                    "crop_name": "Paddy",
                    "variety": "IR-64",
                    "cultivated_area": "2.0",
                    "area_unit": "acre",
                    "season": "Kharif",
                    "sowing_date": "2026-06-01",
                    "expected_harvest_date": "2026-10-15",
                    "status": "growing",
                    "description": "Irrigated paddy",
                    "image": img,
                },
            )
        self.assertRedirects(add_res, "/farmer/crops/", fetch_redirect_response=False)
        crop_id = str(self.collections["crops"].docs[0]["_id"])

        # List & Detail
        self.assertContains(self.client.get("/farmer/crops/"), "Paddy")
        self.assertContains(self.client.get(f"/farmer/crops/{crop_id}/"), "IR-64")

        # Edit
        edit_res = self.client.post(
            f"/farmer/crops/{crop_id}/edit/",
            {
                "crop_name": "Paddy Updated",
                "variety": "IR-64",
                "cultivated_area": "2.5",
                "area_unit": "acre",
                "season": "Kharif",
                "sowing_date": "2026-06-01",
                "expected_harvest_date": "2026-10-20",
                "status": "near_harvest",
                "description": "Updated",
            },
        )
        self.assertRedirects(edit_res, f"/farmer/crops/{crop_id}/", fetch_redirect_response=False)
        self.assertEqual(self.collections["crops"].docs[0]["crop_name"], "Paddy Updated")

        # Delete confirmation GET + POST
        self.assertEqual(self.client.get(f"/farmer/crops/{crop_id}/delete/").status_code, 200)
        del_res = self.client.post(f"/farmer/crops/{crop_id}/delete/")
        self.assertRedirects(del_res, "/farmer/crops/", fetch_redirect_response=False)
        self.assertEqual(len(self.collections["crops"].docs), 0)

    def test_9_to_11_activity_crud_and_own_crop_restriction(self) -> None:
        own_crop_id = str(self._seed_crop(self.farmer1["_id"], "Ragi"))
        other_crop_id = str(self._seed_crop(self.farmer2["_id"], "Wheat"))
        self._login("kiran@example.com")

        # Cannot record activity against another farmer's crop
        bad_res = self.client.post(
            "/farmer/activities/add/",
            {
                "crop_id": other_crop_id,
                "activity_type": "fertilizer",
                "activity_name": "Urea Top Dress",
                "activity_date": "2026-07-01",
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertContains(bad_res, "does not belong to you")
        self.assertEqual(len(self.collections["farm_activities"].docs), 0)

        # Valid activity on own crop
        add_res = self.client.post(
            "/farmer/activities/add/",
            {
                "crop_id": own_crop_id,
                "activity_type": "fertilizer",
                "activity_name": "Compost Application",
                "activity_date": "2026-07-01",
                "quantity": "50",
                "quantity_unit": "kg",
                "product_details": "Organic compost",
                "description": "Applied evenly",
            },
        )
        self.assertRedirects(add_res, "/farmer/activities/", fetch_redirect_response=False)
        act_id = str(self.collections["farm_activities"].docs[0]["_id"])

        # Edit
        edit_res = self.client.post(
            f"/farmer/activities/{act_id}/edit/",
            {
                "crop_id": own_crop_id,
                "activity_type": "irrigation",
                "activity_name": "Sprinkler Watering",
                "activity_date": "2026-07-02",
                "description": "Morning cycle",
            },
        )
        self.assertRedirects(edit_res, f"/farmer/activities/{act_id}/", fetch_redirect_response=False)
        self.assertEqual(
            self.collections["farm_activities"].docs[0]["activity_name"],
            "Sprinkler Watering",
        )

        # Delete
        del_res = self.client.post(f"/farmer/activities/{act_id}/delete/")
        self.assertRedirects(del_res, "/farmer/activities/", fetch_redirect_response=False)
        self.assertEqual(len(self.collections["farm_activities"].docs), 0)

    def test_12_and_13_advisories_published_valid_and_read_only(self) -> None:
        valid_id = str(self._seed_advisory(status="published", valid_days_offset=10))
        draft_id = str(self._seed_advisory(status="draft", valid_days_offset=10))
        expired_id = str(self._seed_advisory(status="published", valid_days_offset=-1))

        self._login("kiran@example.com")
        list_res = self.client.get("/farmer/advisories/")
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, "Advisory (published)")
        self.assertNotContains(list_res, "Advisory (draft)")

        self.assertEqual(self.client.get(f"/farmer/advisories/{valid_id}/").status_code, 200)
        self.assertEqual(self.client.get(f"/farmer/advisories/{draft_id}/").status_code, 404)
        self.assertEqual(self.client.get(f"/farmer/advisories/{expired_id}/").status_code, 404)

    def test_14_farmer_cannot_access_other_farmers_records(self) -> None:
        other_crop_id = str(self._seed_crop(self.farmer2["_id"], "Maize"))
        other_act_id = str(
            self.collections["farm_activities"].insert_one(
                {
                    "farmer_id": self.farmer2["_id"],
                    "crop_id": ObjectId(other_crop_id),
                    "activity_type": "other",
                    "activity_name": "Weeding",
                    "activity_date": datetime.now(timezone.utc),
                }
            ).inserted_id
        )

        self._login("kiran@example.com")
        for url in (
            f"/farmer/crops/{other_crop_id}/",
            f"/farmer/crops/{other_crop_id}/edit/",
            f"/farmer/crops/{other_crop_id}/delete/",
            f"/farmer/activities/{other_act_id}/",
            f"/farmer/activities/{other_act_id}/edit/",
            f"/farmer/activities/{other_act_id}/delete/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_15_and_16_unauthenticated_and_non_farmer_roles_blocked(self) -> None:
        farmer_urls = (
            "/farmer/dashboard/",
            "/farmer/profile/",
            "/farmer/profile/edit/",
            "/farmer/crops/",
            "/farmer/crops/add/",
            "/farmer/activities/",
            "/farmer/activities/add/",
            "/farmer/advisories/",
        )
        for url in farmer_urls:
            self.assertRedirects(self.client.get(url), "/login/", fetch_redirect_response=False)

        for email in ("officer@example.com", "admin@example.com"):
            self._login(email)
            for url in farmer_urls:
                self.assertEqual(self.client.get(url).status_code, 403)
