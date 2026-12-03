"""Comprehensive tests for Administrator Dashboard, Management Modules, Reports, and Security."""

import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from bson import ObjectId
from django.contrib.auth.hashers import check_password, make_password
from django.test import Client, SimpleTestCase
from pymongo.errors import DuplicateKeyError


class MockCursor:
    """In-memory PyMongo cursor supporting sort, skip, limit, and iteration."""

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

    def skip(self, count: int):
        if count > 0:
            self._docs = self._docs[count:]
        return self

    def limit(self, count: int):
        if count > 0:
            self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(dict(d) for d in self._docs)


class InMemoryCollection:
    """In-memory PyMongo collection mock supporting queries and aggregation."""

    def __init__(self, unique_fields: tuple[str, ...] = ()) -> None:
        self.docs: list[dict] = []
        self.unique_fields = unique_fields

    def _matches(self, doc: dict, query: dict) -> bool:
        for key, cond in query.items():
            if key == "$or":
                if not any(self._matches(doc, sub) for sub in cond):
                    return False
                continue
            val = doc.get(key)
            if isinstance(cond, dict):
                if "$in" in cond and val not in cond["$in"]:
                    return False
                if "$lte" in cond and (val is None or val > cond["$lte"]):
                    return False
                if "$gte" in cond and (val is None or val < cond["$gte"]):
                    return False
                if "$regex" in cond:
                    flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
                    if val is None or not re.search(cond["$regex"], str(val), flags):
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

    def aggregate(self, pipeline: list[dict]):
        rows = list(self.docs)
        for stage in pipeline:
            if "$group" in stage:
                spec = stage["$group"]
                id_expr = spec["_id"]
                counts: dict[str, int] = {}
                for doc in rows:
                    if isinstance(id_expr, dict) and "$ifNull" in id_expr:
                        field = id_expr["$ifNull"][0].lstrip("$")
                        default = id_expr["$ifNull"][1]
                        key = doc.get(field) or default
                    else:
                        field = str(id_expr).lstrip("$")
                        key = doc.get(field)
                    counts[key] = counts.get(key, 0) + 1
                rows = [{"_id": k, "count": v} for k, v in counts.items()]
            elif "$sort" in stage:
                for field, order in reversed(list(stage["$sort"].items())):
                    rows.sort(
                        key=lambda r: (r.get(field) is None, r.get(field)),
                        reverse=(order == -1),
                    )
        return iter(rows)


class InMemoryMongoDB:
    """Container for mocked MongoDB collections."""

    def __init__(self) -> None:
        self.collections = {
            "users": InMemoryCollection(unique_fields=("email",)),
            "farmers": InMemoryCollection(),
            "crops": InMemoryCollection(),
            "farm_activities": InMemoryCollection(),
            "advisories": InMemoryCollection(),
            "notifications": InMemoryCollection(),
        }

    def get_collection(self, name: str) -> InMemoryCollection:
        return self.collections[name]


class AdminDashboardTests(SimpleTestCase):
    """End-to-end tests for all Administrator Dashboard and Management Modules."""

    def setUp(self) -> None:
        self.db = InMemoryMongoDB()
        self.patcher = patch(
            "config.database.get_collection", side_effect=self.db.get_collection
        )
        self.patcher2 = patch(
            "dashboard.admin_services.get_collection", side_effect=self.db.get_collection
        )
        self.patcher3 = patch(
            "utils.db_service.get_collection", side_effect=self.db.get_collection
        )
        self.patcher.start()
        self.patcher2.start()
        self.patcher3.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.patcher2.stop)
        self.addCleanup(self.patcher3.stop)

        now = datetime.now(timezone.utc)
        self.admin_pw = "AdminPass123"
        self.admin_id = self.db.collections["users"].insert_one(
            {
                "full_name": "Portal Admin",
                "email": "admin@example.com",
                "password_hash": make_password(self.admin_pw),
                "role": "admin",
                "is_active": True,
                "created_at": now,
            }
        ).inserted_id

        self.officer_id = self.db.collections["users"].insert_one(
            {
                "full_name": "Officer Rao",
                "email": "officer@example.com",
                "password_hash": make_password("OfficerPass123"),
                "role": "officer",
                "is_active": True,
                "mobile": "9876543210",
                "created_at": now,
            }
        ).inserted_id

        self.farmer_id = self.db.collections["users"].insert_one(
            {
                "full_name": "Farmer Gowda",
                "email": "farmer@example.com",
                "password_hash": make_password("FarmerPass123"),
                "role": "farmer",
                "is_active": True,
                "created_at": now,
            }
        ).inserted_id

        self.db.collections["farmers"].insert_one(
            {
                "user_id": self.farmer_id,
                "mobile": "9123456789",
                "village": "Hebbal",
                "district": "Bengaluru",
                "state": "Karnataka",
                "land_area": 4.5,
                "land_unit": "acre",
                "created_at": now,
            }
        )

        self.crop_id = self.db.collections["crops"].insert_one(
            {
                "farmer_id": self.farmer_id,
                "crop_name": "Paddy",
                "variety": "Sona Masoori",
                "cultivated_area": 2.5,
                "area_unit": "acre",
                "season": "Kharif",
                "sowing_date": now - timedelta(days=20),
                "expected_harvest_date": now + timedelta(days=90),
                "status": "growing",
                "description": "Main paddy plot",
                "created_at": now,
            }
        ).inserted_id

        self.activity_id = self.db.collections["farm_activities"].insert_one(
            {
                "farmer_id": self.farmer_id,
                "crop_id": self.crop_id,
                "activity_type": "irrigation",
                "activity_name": "Canal Irrigation",
                "activity_date": now - timedelta(days=2),
                "description": "Irrigated plot A",
                "created_at": now,
            }
        ).inserted_id

        self.advisory_draft_id = self.db.collections["advisories"].insert_one(
            {
                "officer_id": self.officer_id,
                "title": "Paddy Blast Alert",
                "crop_name": "Paddy",
                "crop_variety": "Sona Masoori",
                "season": "Kharif",
                "growth_stage": "Vegetative",
                "recommendations": "Spray tricyclazole.",
                "precautions": "Wear gloves.",
                "valid_from": now - timedelta(days=1),
                "valid_until": now + timedelta(days=15),
                "status": "draft",
                "published_at": None,
                "created_at": now,
            }
        ).inserted_id

        self.advisory_pub_id = self.db.collections["advisories"].insert_one(
            {
                "officer_id": self.officer_id,
                "title": "Ragi Sowing Guide",
                "crop_name": "Ragi",
                "season": "Kharif",
                "growth_stage": "Sowing",
                "recommendations": "Use certified seeds.",
                "precautions": "Avoid waterlogging.",
                "valid_from": now - timedelta(days=1),
                "valid_until": now + timedelta(days=15),
                "status": "published",
                "published_at": now,
                "created_at": now,
            }
        ).inserted_id

    def _login_as(self, email: str, password: str) -> None:
        self.client.post("/logout/")
        resp = self.client.post("/login/", {"email": email, "password": password})
        self.assertEqual(resp.status_code, 302)

    # 1, 2, 3: Admin login, dashboard load, 6 summary cards
    def test_admin_login_and_dashboard_summary_cards(self) -> None:
        resp = self.client.post(
            "/login/",
            {"email": "admin@example.com", "password": self.admin_pw},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Portal Admin")
        self.assertEqual(resp.context["stats"]["total_farmers"], 1)
        self.assertEqual(resp.context["stats"]["total_officers"], 1)
        self.assertEqual(resp.context["stats"]["total_crops"], 1)
        self.assertEqual(resp.context["stats"]["total_activities"], 1)
        self.assertEqual(resp.context["stats"]["total_advisories"], 2)
        self.assertEqual(resp.context["stats"]["active_users"], 3)

    # 4, 5, 9: User list, search/filter, no password hashes, toggle + last-admin protection
    def test_user_management_search_filter_and_last_admin_protection(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)

        resp = self.client.get("/admin-dashboard/users/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Farmer Gowda")
        self.assertContains(resp, "Officer Rao")
        self.assertNotContains(resp, "pbkdf2_")

        resp_filtered = self.client.get("/admin-dashboard/users/?role=officer&q=Rao")
        self.assertEqual(resp_filtered.status_code, 200)
        self.assertEqual(len(resp_filtered.context["users"]), 1)

        # Deactivating last active admin must be blocked
        resp_block = self.client.post(
            f"/admin-dashboard/users/{self.admin_id}/toggle-status/",
            follow=True,
        )
        self.assertEqual(resp_block.status_code, 200)
        admin_doc = self.db.collections["users"].find_one({"_id": self.admin_id})
        self.assertTrue(admin_doc["is_active"])

        # Deactivating and re-activating farmer works
        self.client.post(f"/admin-dashboard/users/{self.farmer_id}/toggle-status/")
        self.assertFalse(
            self.db.collections["users"].find_one({"_id": self.farmer_id})["is_active"]
        )
        self.client.post(f"/admin-dashboard/users/{self.farmer_id}/toggle-status/")
        self.assertTrue(
            self.db.collections["users"].find_one({"_id": self.farmer_id})["is_active"]
        )

    # 6: Farmer management
    def test_farmer_management_search_and_detail(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)
        resp = self.client.get("/admin-dashboard/farmers/?q=Bengaluru")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Farmer Gowda")

        detail = self.client.get(f"/admin-dashboard/farmers/{self.farmer_id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Sona Masoori")
        self.assertContains(detail, "Canal Irrigation")

    # 7, 8: Officer creation with hashed password and server-enforced role
    def test_admin_can_create_officer_with_hashed_password(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)
        resp = self.client.post(
            "/admin-dashboard/officers/add/",
            {
                "full_name": "Officer Meera",
                "email": "meera@example.com",
                "mobile": "9988776655",
                "password": "StrongPass99",
                "confirm_password": "StrongPass99",
                "role": "admin",  # Untrusted field must be ignored
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        created = self.db.collections["users"].find_one({"email": "meera@example.com"})
        self.assertIsNotNone(created)
        self.assertEqual(created["role"], "officer")
        self.assertNotEqual(created["password_hash"], "StrongPass99")
        self.assertTrue(check_password("StrongPass99", created["password_hash"]))

    # 10, 11: Crop & activity monitoring
    def test_crop_and_activity_monitoring(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)
        crop_resp = self.client.get("/admin-dashboard/crops/?status=growing&season=Kharif")
        self.assertEqual(crop_resp.status_code, 200)
        self.assertContains(crop_resp, "Paddy")

        crop_detail = self.client.get(f"/admin-dashboard/crops/{self.crop_id}/")
        self.assertEqual(crop_detail.status_code, 200)
        self.assertContains(crop_detail, "Farmer Gowda")

        act_resp = self.client.get("/admin-dashboard/activities/?activity_type=irrigation")
        self.assertEqual(act_resp.status_code, 200)
        self.assertContains(act_resp, "Canal Irrigation")

        act_detail = self.client.get(f"/admin-dashboard/activities/{self.activity_id}/")
        self.assertEqual(act_detail.status_code, 200)
        self.assertContains(act_detail, "Paddy")

    # 12, 13, 14, 19: Advisory management, publish/unpublish reflected in Farmer Dashboard, delete confirmation & CSRF
    def test_advisory_publish_unpublish_reflected_to_farmer_and_delete_confirm(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)

        # Publish draft advisory
        self.client.post(f"/admin-dashboard/advisories/{self.advisory_draft_id}/publish/")
        adv = self.db.collections["advisories"].find_one({"_id": self.advisory_draft_id})
        self.assertEqual(adv["status"], "published")

        # Farmer now sees it
        self._login_as("farmer@example.com", "FarmerPass123")
        farmer_adv_resp = self.client.get("/farmer/advisories/")
        self.assertEqual(farmer_adv_resp.status_code, 200)
        self.assertContains(farmer_adv_resp, "Paddy Blast Alert")

        # Admin unpublishes it
        self._login_as("admin@example.com", self.admin_pw)
        self.client.post(f"/admin-dashboard/advisories/{self.advisory_draft_id}/unpublish/")
        self._login_as("farmer@example.com", "FarmerPass123")
        farmer_adv_resp2 = self.client.get("/farmer/advisories/")
        self.assertNotContains(farmer_adv_resp2, "Paddy Blast Alert")

        # Delete confirmation page on GET, deletion on POST
        self._login_as("admin@example.com", self.admin_pw)
        confirm_get = self.client.get(
            f"/admin-dashboard/advisories/{self.advisory_draft_id}/delete/"
        )
        self.assertEqual(confirm_get.status_code, 200)
        self.assertContains(confirm_get, "Confirm Advisory Deletion")

        self.client.post(f"/admin-dashboard/advisories/{self.advisory_draft_id}/delete/")
        self.assertIsNone(
            self.db.collections["advisories"].find_one({"_id": self.advisory_draft_id})
        )

        # CSRF check on POST endpoint
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_resp = csrf_client.post(
            f"/admin-dashboard/advisories/{self.advisory_pub_id}/unpublish/"
        )
        self.assertEqual(csrf_resp.status_code, 403)

    # 15: Reports & analytics
    def test_reports_show_real_aggregations(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)
        resp = self.client.get("/admin-dashboard/reports/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Bengaluru")
        self.assertContains(resp, "Paddy")
        self.assertEqual(resp.context["reports"]["advisory_published_count"], 1)
        self.assertEqual(resp.context["reports"]["advisory_draft_count"], 1)

    # 16, 17, 18, 20: Role-based access control, invalid ObjectId, Farmer & Officer dashboards intact
    def test_rbac_invalid_objectid_and_other_dashboards_intact(self) -> None:
        # Farmer blocked from admin pages
        self._login_as("farmer@example.com", "FarmerPass123")
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/admin-dashboard/users/").status_code, 403)
        self.assertEqual(self.client.get("/farmer/dashboard/").status_code, 200)

        # Officer blocked from admin pages
        self._login_as("officer@example.com", "OfficerPass123")
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/admin-dashboard/officers/").status_code, 403)
        self.assertEqual(self.client.get("/officer/dashboard/").status_code, 200)

        # Invalid ObjectIds handled safely
        self._login_as("admin@example.com", self.admin_pw)
        for url in (
            "/admin-dashboard/users/not-an-id/",
            "/admin-dashboard/farmers/not-an-id/",
            "/admin-dashboard/officers/not-an-id/",
            "/admin-dashboard/crops/not-an-id/",
            "/admin-dashboard/activities/not-an-id/",
            "/admin-dashboard/advisories/not-an-id/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404)

    # Profile edit cannot change role
    def test_admin_profile_edit_preserves_role(self) -> None:
        self._login_as("admin@example.com", self.admin_pw)
        resp = self.client.post(
            "/admin-dashboard/profile/edit/",
            {"full_name": "Updated Admin", "mobile": "9000011111", "role": "farmer"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        updated = self.db.collections["users"].find_one({"_id": self.admin_id})
        self.assertEqual(updated["full_name"], "Updated Admin")
        self.assertEqual(updated["role"], "admin")
