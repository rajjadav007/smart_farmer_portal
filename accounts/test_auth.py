"""Comprehensive tests for authentication, RBAC, and MongoDB user/farmer services."""

from io import StringIO
from unittest.mock import patch

from bson import ObjectId
from django.contrib.auth.hashers import check_password, make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase

from accounts.services import UserService
from dashboard.test_farmer_modules import InMemoryCollection


class AuthAndRBACTests(SimpleTestCase):
    """End-to-end tests for registration, login, logout, RBAC, and admin creation."""

    def setUp(self) -> None:
        self.users_col = InMemoryCollection(unique_fields=("email",))
        self.farmers_col = InMemoryCollection()
        self.collections = {
            "users": self.users_col,
            "farmers": self.farmers_col,
            "crops": InMemoryCollection(),
            "farm_activities": InMemoryCollection(),
            "advisories": InMemoryCollection(),
        }
        self.patcher = patch(
            "utils.db_service.get_collection",
            side_effect=lambda name: self.collections[name],
        )
        self.patcher.start()
        self.client = Client()

    def tearDown(self) -> None:
        self.patcher.stop()

    def _register_payload(self, **overrides) -> dict:
        data = {
            "full_name": "Ramesh Gowda",
            "email": "Ramesh.Gowda@Example.com",
            "password": "Password123",
            "confirm_password": "Password123",
            "mobile": "9876543210",
            "village": "Mandya",
            "district": "Mandya",
            "state": "Karnataka",
            "land_area": "3.5",
            "land_unit": "acre",
        }
        data.update(overrides)
        return data

    def _insert_user(
        self,
        email: str,
        password: str,
        role: str,
        full_name: str = "Test User",
        is_active: bool = True,
    ) -> dict:
        doc = {
            "_id": ObjectId(),
            "full_name": full_name,
            "email": email.strip().lower(),
            "password_hash": make_password(password),
            "role": role,
            "is_active": is_active,
        }
        self.users_col.docs.append(doc)
        return doc

    def test_1_farmer_registration_works(self) -> None:
        response = self.client.post("/register/", self._register_payload())
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertEqual(len(self.users_col.docs), 1)
        self.assertEqual(len(self.farmers_col.docs), 1)

        user = self.users_col.docs[0]
        farmer = self.farmers_col.docs[0]
        self.assertEqual(user["email"], "ramesh.gowda@example.com")
        self.assertEqual(user["role"], "farmer")
        self.assertTrue(user["is_active"])
        self.assertIsInstance(farmer["user_id"], ObjectId)
        self.assertEqual(farmer["user_id"], user["_id"])

    def test_2_duplicate_email_registration_rejected(self) -> None:
        self.client.post("/register/", self._register_payload())
        response = self.client.post(
            "/register/",
            self._register_payload(email="  ramesh.gowda@example.com "),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertEqual(len(self.users_col.docs), 1)
        self.assertEqual(len(self.farmers_col.docs), 1)

    def test_3_password_stored_as_hash(self) -> None:
        self.client.post("/register/", self._register_payload())
        user = self.users_col.docs[0]
        self.assertNotEqual(user["password_hash"], "Password123")
        self.assertNotIn("password", user)
        self.assertTrue(check_password("Password123", user["password_hash"]))

    def test_4_correct_login_works_and_cycles_session(self) -> None:
        user = self._insert_user("farmer@example.com", "Secret123", "farmer", "Asha")
        session = self.client.session
        session["stale"] = "value"
        session.save()
        old_key = session.session_key

        response = self.client.post(
            "/login/",
            {"email": "  FARMER@Example.com ", "password": "Secret123"},
        )
        self.assertRedirects(response, "/farmer/dashboard/", fetch_redirect_response=False)
        self.assertEqual(self.client.session["user_id"], str(user["_id"]))
        self.assertEqual(self.client.session["user_role"], "farmer")
        self.assertNotIn("password", self.client.session)
        self.assertNotIn("password_hash", self.client.session)
        self.assertNotEqual(self.client.session.session_key, old_key)

    def test_5_incorrect_password_rejected(self) -> None:
        self._insert_user("farmer@example.com", "Secret123", "farmer")
        response = self.client.post(
            "/login/",
            {"email": "farmer@example.com", "password": "WrongPassword1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid email or password.")
        self.assertNotIn("user_id", self.client.session)

    def test_6_inactive_users_cannot_login(self) -> None:
        self._insert_user(
            "inactive@example.com", "Secret123", "farmer", is_active=False
        )
        response = self.client.post(
            "/login/",
            {"email": "inactive@example.com", "password": "Secret123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "inactive")
        self.assertNotIn("user_id", self.client.session)

    def test_7_farmer_redirects_to_farmer_dashboard(self) -> None:
        self._insert_user("f@example.com", "Secret123", "farmer")
        response = self.client.post(
            "/login/", {"email": "f@example.com", "password": "Secret123"}
        )
        self.assertRedirects(response, "/farmer/dashboard/", fetch_redirect_response=False)

    def test_8_officer_redirects_to_officer_dashboard(self) -> None:
        self._insert_user("o@example.com", "Secret123", "officer")
        response = self.client.post(
            "/login/", {"email": "o@example.com", "password": "Secret123"}
        )
        self.assertRedirects(response, "/officer/dashboard/", fetch_redirect_response=False)

    def test_9_admin_redirects_to_admin_dashboard(self) -> None:
        self._insert_user("a@example.com", "Secret123", "admin")
        response = self.client.post(
            "/login/", {"email": "a@example.com", "password": "Secret123"}
        )
        self.assertRedirects(response, "/admin-dashboard/", fetch_redirect_response=False)

    def test_10_unauthenticated_users_cannot_access_protected_pages(self) -> None:
        for url in ("/farmer/dashboard/", "/officer/dashboard/", "/admin-dashboard/"):
            response = self.client.get(url)
            self.assertRedirects(response, "/login/", fetch_redirect_response=False)

    def test_11_farmers_cannot_access_officer_or_admin_pages(self) -> None:
        self._insert_user("f@example.com", "Secret123", "farmer")
        self.client.post("/login/", {"email": "f@example.com", "password": "Secret123"})

        self.assertEqual(self.client.get("/farmer/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/officer/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/admin-dashboard/create-officer/").status_code, 403)

    def test_12_officers_cannot_access_admin_or_farmer_pages(self) -> None:
        self._insert_user("o@example.com", "Secret123", "officer")
        self.client.post("/login/", {"email": "o@example.com", "password": "Secret123"})

        self.assertEqual(self.client.get("/officer/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/farmer/dashboard/").status_code, 403)

    def test_13_logout_clears_session_and_requires_post(self) -> None:
        self._insert_user("f@example.com", "Secret123", "farmer")
        self.client.post("/login/", {"email": "f@example.com", "password": "Secret123"})
        self.assertIn("user_id", self.client.session)

        # GET logout should not log out (405 Method Not Allowed)
        self.assertEqual(self.client.get("/logout/").status_code, 405)

        response = self.client.post("/logout/")
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertNotIn("user_id", self.client.session)
        self.assertRedirects(
            self.client.get("/farmer/dashboard/"),
            "/login/",
            fetch_redirect_response=False,
        )

    def test_14_public_registration_cannot_create_officer_or_admin(self) -> None:
        for attempted_role in ("admin", "officer"):
            email = f"{attempted_role}@example.com"
            response = self.client.post(
                "/register/",
                self._register_payload(email=email, role=attempted_role),
            )
            self.assertRedirects(response, "/login/", fetch_redirect_response=False)
            created = self.users_col.find_one({"email": email})
            self.assertIsNotNone(created)
            self.assertEqual(created["role"], "farmer")

    def test_15_invalid_objectid_and_missing_user_handled_safely(self) -> None:
        session = self.client.session
        session["user_id"] = "not-a-valid-objectid"
        session["user_role"] = "admin"
        session.save()

        response = self.client.get("/admin-dashboard/")
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertNotIn("user_id", self.client.session)

        # Valid ObjectId that does not exist in MongoDB
        session = self.client.session
        session["user_id"] = str(ObjectId())
        session["user_role"] = "farmer"
        session.save()

        response2 = self.client.get("/farmer/dashboard/")
        self.assertRedirects(response2, "/login/", fetch_redirect_response=False)
        self.assertNotIn("user_id", self.client.session)

    def test_admin_can_create_officer_and_non_admin_blocked(self) -> None:
        farmer = self._insert_user("f@example.com", "Secret123", "farmer")
        with self.assertRaises(PermissionError):
            UserService().create_staff_account(
                creator_user_id=farmer["_id"],
                full_name="Officer One",
                email="officer1@example.com",
                password="Password123",
                confirm_password="Password123",
                role="officer",
            )

        self._insert_user("admin@example.com", "AdminPass123", "admin")
        self.client.post(
            "/login/", {"email": "admin@example.com", "password": "AdminPass123"}
        )
        response = self.client.post(
            "/admin-dashboard/create-officer/",
            {
                "full_name": "Officer Two",
                "email": "officer2@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "role": "officer",
            },
        )
        self.assertRedirects(response, "/admin-dashboard/", fetch_redirect_response=False)
        officer = self.users_col.find_one({"email": "officer2@example.com"})
        self.assertIsNotNone(officer)
        self.assertEqual(officer["role"], "officer")

    def test_create_admin_management_command(self) -> None:
        out = StringIO()
        with patch("getpass.getpass", side_effect=["AdminPass123", "AdminPass123"]):
            call_command(
                "create_admin",
                full_name="Portal Admin",
                email="SuperAdmin@Example.com",
                stdout=out,
            )
        admin_doc = self.users_col.find_one({"email": "superadmin@example.com"})
        self.assertIsNotNone(admin_doc)
        self.assertEqual(admin_doc["role"], "admin")
        self.assertTrue(check_password("AdminPass123", admin_doc["password_hash"]))

        # Duplicate email should raise CommandError
        with patch("getpass.getpass", side_effect=["AdminPass123", "AdminPass123"]):
            with self.assertRaises(CommandError):
                call_command(
                    "create_admin",
                    full_name="Portal Admin 2",
                    email="superadmin@example.com",
                )
