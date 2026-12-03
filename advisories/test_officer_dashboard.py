"""Comprehensive tests for Agricultural Officer Dashboard, Profile, Advisory CRUD, Security, and Farmer Integration."""

import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from bson import ObjectId
from django.contrib.auth.hashers import make_password
from django.test import SimpleTestCase
from pymongo.errors import DuplicateKeyError


class MockCursor:
    """Minimal PyMongo cursor mock supporting sort, limit, and iteration."""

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
    """In-memory PyMongo collection mock supporting $lte, $gte, $or, and $regex."""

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


class OfficerDashboardTests(SimpleTestCase):
    """Test suite covering all 18 Officer Dashboard, Security, and Farmer Integration checks."""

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

        self.officer1 = self._create_user(
            "officer1@example.com", "Pass1234", "officer", "Dr. Asha Rao"
        )
        self.officer2 = self._create_user(
            "officer2@example.com", "Pass1234", "officer", "Dr. Ravi Verma"
        )
        self.farmer = self._create_user(
            "farmer@example.com", "Pass1234", "farmer", "Kiran Kumar"
        )
        self.admin = self._create_user(
            "admin@example.com", "Pass1234", "admin", "Portal Admin"
        )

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
            "created_at": datetime.now(timezone.utc),
        }
        self.collections["users"].insert_one(doc)
        return doc

    def _login(self, email: str, password: str = "Pass1234"):
        self.client.post("/logout/")
        return self.client.post("/login/", {"email": email, "password": password})

    def _advisory_payload(self, **overrides) -> dict:
        today = datetime.now(timezone.utc).date()
        base = {
            "title": "Kharif Paddy Nutrient Plan",
            "crop_name": "Paddy",
            "crop_variety": "Sona Masoori",
            "season": "Kharif",
            "growth_stage": "Vegetative",
            "recommendations": "Apply split nitrogen dose after weeding.",
            "precautions": "Avoid spraying during heavy rain.",
            "valid_from": (today - timedelta(days=1)).isoformat(),
            "valid_until": (today + timedelta(days=14)).isoformat(),
            "status": "draft",
        }
        base.update(overrides)
        return base

    def test_01_and_02_officer_login_and_dashboard_open(self) -> None:
        res = self._login("officer1@example.com")
        self.assertRedirects(res, "/officer/dashboard/", fetch_redirect_response=False)

        dash = self.client.get("/officer/dashboard/")
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "Welcome, Dr. Asha Rao!")
        self.assertContains(dash, "Create New Advisory")
        self.assertContains(dash, "View All Advisories")
        self.assertContains(dash, "View Published Advisories")
        self.assertContains(dash, "View Draft Advisories")
        self.assertContains(dash, "My Profile")

    def test_03_summary_cards_reflect_actual_mongodb_records(self) -> None:
        self._login("officer1@example.com")
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Paddy Adv 1", crop_name="Paddy", status="published"),
        )
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Paddy Adv 2", crop_name="paddy", status="draft"),
        )
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Maize Adv", crop_name="Maize", status="published"),
        )

        dash = self.client.get("/officer/dashboard/")
        self.assertEqual(dash.context["stats"]["total_advisories"], 3)
        self.assertEqual(dash.context["stats"]["published_advisories"], 2)
        self.assertEqual(dash.context["stats"]["draft_advisories"], 1)
        self.assertEqual(dash.context["stats"]["crop_categories_covered"], 2)

    def test_04_05_06_07_create_draft_publish_and_unpublish_advisory(self) -> None:
        self._login("officer1@example.com")

        # Create as draft
        create_res = self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Ragi Drought Care", crop_name="Ragi", status="draft"),
        )
        self.assertEqual(len(self.collections["advisories"].docs), 1)
        adv = self.collections["advisories"].docs[0]
        adv_id = str(adv["_id"])
        self.assertEqual(adv["status"], "draft")
        self.assertEqual(adv["officer_id"], self.officer1["_id"])
        self.assertIsInstance(adv["valid_from"], datetime)
        self.assertRedirects(
            create_res, f"/officer/advisories/{adv_id}/", fetch_redirect_response=False
        )

        # Publish
        pub_res = self.client.post(f"/officer/advisories/{adv_id}/publish/")
        self.assertRedirects(pub_res, "/officer/advisories/", fetch_redirect_response=False)
        self.assertEqual(self.collections["advisories"].docs[0]["status"], "published")

        # Unpublish back to draft
        unpub_res = self.client.post(f"/officer/advisories/{adv_id}/unpublish/")
        self.assertRedirects(unpub_res, "/officer/advisories/", fetch_redirect_response=False)
        self.assertEqual(self.collections["advisories"].docs[0]["status"], "draft")

    def test_08_and_09_officer_can_edit_and_delete_own_advisory(self) -> None:
        self._login("officer1@example.com")
        self.client.post("/officer/advisories/add/", self._advisory_payload())
        adv_id = str(self.collections["advisories"].docs[0]["_id"])

        # Edit
        edit_res = self.client.post(
            f"/officer/advisories/{adv_id}/edit/",
            self._advisory_payload(title="Updated Paddy Plan", status="published"),
        )
        self.assertRedirects(
            edit_res, f"/officer/advisories/{adv_id}/", fetch_redirect_response=False
        )
        self.assertEqual(
            self.collections["advisories"].docs[0]["title"], "Updated Paddy Plan"
        )
        self.assertEqual(self.collections["advisories"].docs[0]["status"], "published")

        # Delete confirmation GET + POST
        confirm_res = self.client.get(f"/officer/advisories/{adv_id}/delete/")
        self.assertEqual(confirm_res.status_code, 200)
        self.assertContains(confirm_res, "Confirm Delete Advisory")

        del_res = self.client.post(f"/officer/advisories/{adv_id}/delete/")
        self.assertRedirects(del_res, "/officer/advisories/", fetch_redirect_response=False)
        self.assertEqual(len(self.collections["advisories"].docs), 0)

    def test_10_and_11_officer_cannot_edit_publish_or_delete_other_officer_advisory(self) -> None:
        self._login("officer1@example.com")
        self.client.post("/officer/advisories/add/", self._advisory_payload(title="Officer1 Only"))
        adv_id = str(self.collections["advisories"].docs[0]["_id"])

        # Switch to officer2
        self._login("officer2@example.com")
        self.assertEqual(self.client.get(f"/officer/advisories/{adv_id}/").status_code, 404)
        self.assertEqual(self.client.get(f"/officer/advisories/{adv_id}/edit/").status_code, 404)
        self.assertEqual(
            self.client.post(
                f"/officer/advisories/{adv_id}/edit/",
                self._advisory_payload(title="Hijacked"),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/officer/advisories/{adv_id}/publish/").status_code, 404
        )
        self.assertEqual(
            self.client.post(f"/officer/advisories/{adv_id}/delete/").status_code, 404
        )
        self.assertEqual(len(self.collections["advisories"].docs), 1)
        self.assertEqual(self.collections["advisories"].docs[0]["title"], "Officer1 Only")

    def test_12_13_14_farmer_sees_published_valid_not_draft_or_expired_and_read_only(self) -> None:
        today = datetime.now(timezone.utc).date()
        self._login("officer1@example.com")
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Active Published Adv", status="published"),
        )
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Secret Draft Adv", status="draft"),
        )
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(
                title="Expired Published Adv",
                valid_from=(today - timedelta(days=20)).isoformat(),
                valid_until=(today - timedelta(days=5)).isoformat(),
                status="published",
            ),
        )
        active_id = str(self.collections["advisories"].docs[0]["_id"])

        # Farmer login
        self._login("farmer@example.com")
        farmer_list = self.client.get("/farmer/advisories/")
        self.assertEqual(farmer_list.status_code, 200)
        self.assertContains(farmer_list, "Active Published Adv")
        self.assertNotContains(farmer_list, "Secret Draft Adv")
        self.assertNotContains(farmer_list, "Expired Published Adv")

        # Farmer cannot modify via officer endpoints
        self.assertEqual(
            self.client.post(f"/officer/advisories/{active_id}/unpublish/").status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/officer/advisories/{active_id}/delete/").status_code,
            403,
        )

        # Officer unpublishes -> farmer no longer sees it
        self._login("officer1@example.com")
        self.client.post(f"/officer/advisories/{active_id}/unpublish/")
        self._login("farmer@example.com")
        farmer_list_after = self.client.get("/farmer/advisories/")
        self.assertNotContains(farmer_list_after, "Active Published Adv")

    def test_15_and_16_auth_and_role_access_controls(self) -> None:
        officer_urls = (
            "/officer/dashboard/",
            "/officer/profile/",
            "/officer/profile/edit/",
            "/officer/advisories/",
            "/officer/advisories/add/",
        )
        for url in officer_urls:
            self.assertRedirects(self.client.get(url), "/login/", fetch_redirect_response=False)

        # Farmers & admins cannot access officer pages
        for email in ("farmer@example.com", "admin@example.com"):
            self._login(email)
            for url in officer_urls:
                self.assertEqual(self.client.get(url).status_code, 403)

        # Officers cannot access admin pages
        self._login("officer1@example.com")
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/admin-dashboard/create-officer/").status_code, 403)

    def test_17_invalid_object_ids_handled_safely(self) -> None:
        self._login("officer1@example.com")
        for url in (
            "/officer/advisories/not-an-object-id/",
            "/officer/advisories/not-an-object-id/edit/",
            "/officer/advisories/not-an-object-id/delete/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post("/officer/advisories/not-an-object-id/publish/").status_code,
            404,
        )

    def test_18_profile_edit_filter_search_and_validation(self) -> None:
        self._login("officer1@example.com")

        # Profile view & edit (role/status tampering ignored)
        self.assertEqual(self.client.get("/officer/profile/").status_code, 200)
        edit_prof = self.client.post(
            "/officer/profile/edit/",
            {
                "full_name": "Dr. Asha Rao Updated",
                "mobile": "9876543210",
                "role": "admin",
                "is_active": "false",
            },
        )
        self.assertRedirects(edit_prof, "/officer/profile/", fetch_redirect_response=False)
        stored_officer = self.collections["users"].find_one({"_id": self.officer1["_id"]})
        self.assertEqual(stored_officer["full_name"], "Dr. Asha Rao Updated")
        self.assertEqual(stored_officer["mobile"], "9876543210")
        self.assertEqual(stored_officer["role"], "officer")
        self.assertTrue(stored_officer["is_active"])

        # Validation: valid_from > valid_until rejected
        today = datetime.now(timezone.utc).date()
        bad_dates = self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(
                valid_from=(today + timedelta(days=10)).isoformat(),
                valid_until=today.isoformat(),
            ),
        )
        self.assertEqual(bad_dates.status_code, 200)
        self.assertContains(bad_dates, "valid_until must be on or after valid_from")
        self.assertEqual(len(self.collections["advisories"].docs), 0)

        # Filter & Search
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Paddy Pest Alert", crop_name="Paddy", status="published"),
        )
        self.client.post(
            "/officer/advisories/add/",
            self._advisory_payload(title="Maize Draft Note", crop_name="Maize", status="draft"),
        )

        pub_only = self.client.get("/officer/advisories/?status=published")
        self.assertContains(pub_only, "Paddy Pest Alert")
        self.assertNotContains(pub_only, "Maize Draft Note")

        search_maize = self.client.get("/officer/advisories/?q=maize")
        self.assertContains(search_maize, "Maize Draft Note")
        self.assertNotContains(search_maize, "Paddy Pest Alert")
