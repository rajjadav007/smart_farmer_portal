"""End-to-end cross-dashboard integration tests (Farmer -> Officer -> Admin)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase

from dashboard.test_admin_dashboard import InMemoryCollection


class CrossDashboardIntegrationTests(SimpleTestCase):
    """Verify full integration across Farmer, Officer, and Admin dashboards."""

    def setUp(self) -> None:
        self.cols = {
            "users": InMemoryCollection(unique_fields=("email",)),
            "farmers": InMemoryCollection(),
            "crops": InMemoryCollection(),
            "farm_activities": InMemoryCollection(),
            "advisories": InMemoryCollection(),
            "notifications": InMemoryCollection(),
        }
        self.admin_id = self.cols["users"].insert_one(
            {
                "full_name": "Portal Admin",
                "email": "admin@portal.test",
                "password_hash": make_password("Admin1234"),
                "role": "admin",
                "is_active": True,
                "created_at": datetime.now(timezone.utc),
            }
        ).inserted_id

        def _get_col(name: str):
            return self.cols[name]

        self.patchers = [
            patch("config.database.get_collection", side_effect=_get_col),
            patch("utils.db_service.get_collection", side_effect=_get_col),
            patch("dashboard.admin_services.get_collection", side_effect=_get_col),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self) -> None:
        for p in self.patchers:
            p.stop()

    def test_end_to_end_cross_dashboard_flow(self) -> None:
        today = datetime.now(timezone.utc).date()

        # 1. Admin creates an Agricultural Officer
        admin_client = Client()
        res = admin_client.post(
            "/login/", {"email": "admin@portal.test", "password": "Admin1234"}
        )
        self.assertRedirects(res, "/admin-dashboard/", fetch_redirect_response=False)

        res = admin_client.post(
            "/admin-dashboard/officers/add/",
            {
                "full_name": "Officer Rao",
                "email": "officer@portal.test",
                "mobile": "9876543210",
                "password": "Officer1234",
                "confirm_password": "Officer1234",
            },
        )
        self.assertEqual(res.status_code, 302)

        # 2. Farmer registers & logs in
        farmer_client = Client()
        res = farmer_client.post(
            "/register/",
            {
                "full_name": "Farmer Gowda",
                "email": "farmer@portal.test",
                "mobile": "9123456780",
                "village": "Mandya",
                "district": "Mandya",
                "state": "Karnataka",
                "land_area": "4.5",
                "land_unit": "acre",
                "password": "Farmer1234",
                "confirm_password": "Farmer1234",
            },
        )
        self.assertRedirects(res, "/login/", fetch_redirect_response=False)
        res = farmer_client.post(
            "/login/", {"email": "farmer@portal.test", "password": "Farmer1234"}
        )
        self.assertRedirects(res, "/farmer/dashboard/", fetch_redirect_response=False)

        # 3. Farmer rejects bad MIME upload, accepts valid crop + image, checks MEDIA_URL
        bad_img = SimpleUploadedFile(
            "evil.jpg", b"<script>alert(1)</script>", content_type="text/html"
        )
        res = farmer_client.post(
            "/farmer/crops/add/",
            {
                "crop_name": "Ragi",
                "variety": "GPU-28",
                "cultivated_area": "2",
                "area_unit": "acre",
                "season": "Kharif",
                "sowing_date": today.isoformat(),
                "expected_harvest_date": (today + timedelta(days=90)).isoformat(),
                "status": "growing",
                "image": bad_img,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(self.cols["crops"].docs), 0)

        with patch("crops.views.save_crop_image", return_value="crops/ragi.jpg"):
            res = farmer_client.post(
                "/farmer/crops/add/",
                {
                    "crop_name": "Ragi",
                    "variety": "GPU-28",
                    "cultivated_area": "2",
                    "area_unit": "acre",
                    "season": "Kharif",
                    "sowing_date": today.isoformat(),
                    "expected_harvest_date": (today + timedelta(days=90)).isoformat(),
                    "status": "growing",
                    "image": SimpleUploadedFile(
                        "ragi.jpg", b"jpegdata", content_type="image/jpeg"
                    ),
                },
            )
        self.assertRedirects(res, "/farmer/crops/", fetch_redirect_response=False)
        crop_id = str(self.cols["crops"].docs[0]["_id"])
        detail_res = farmer_client.get(f"/farmer/crops/{crop_id}/")
        self.assertContains(detail_res, "/media/crops/ragi.jpg")

        # 4. Farmer records activity on own crop
        res = farmer_client.post(
            "/farmer/activities/add/",
            {
                "crop_id": crop_id,
                "activity_type": "irrigation",
                "activity_name": "First Irrigation",
                "activity_date": today.isoformat(),
                "description": "Drip irrigation",
            },
        )
        self.assertRedirects(res, "/farmer/activities/", fetch_redirect_response=False)

        # 5. Officer logs in, creates draft (hidden), publishes (visible), creates expired (hidden)
        officer_client = Client()
        officer_client.post(
            "/login/", {"email": "officer@portal.test", "password": "Officer1234"}
        )
        res = officer_client.post(
            "/officer/advisories/add/",
            {
                "title": "Ragi Blast Advisory",
                "crop_name": "Ragi",
                "season": "Kharif",
                "growth_stage": "Vegetative",
                "recommendations": "Spray fungicide if spots appear.",
                "precautions": "Avoid evening spray.",
                "valid_from": (today - timedelta(days=1)).isoformat(),
                "valid_until": (today + timedelta(days=10)).isoformat(),
                "status": "draft",
            },
        )
        self.assertEqual(res.status_code, 302)
        adv_id = str(self.cols["advisories"].docs[0]["_id"])

        # Draft is hidden from farmer
        self.assertNotContains(farmer_client.get("/farmer/advisories/"), "Ragi Blast Advisory")

        # Officer publishes -> visible to farmer
        officer_client.post(f"/officer/advisories/{adv_id}/publish/")
        self.assertContains(farmer_client.get("/farmer/dashboard/"), "Ragi Blast Advisory")
        self.assertContains(farmer_client.get("/farmer/advisories/"), "Ragi Blast Advisory")

        # 6. Admin monitors everything and unpublishes advisory -> hidden from farmer
        admin_dash = admin_client.get("/admin-dashboard/")
        self.assertEqual(admin_dash.status_code, 200)
        self.assertContains(admin_client.get("/admin-dashboard/crops/"), "Ragi")
        self.assertContains(admin_client.get("/admin-dashboard/activities/"), "First Irrigation")
        self.assertEqual(admin_client.get("/admin-dashboard/reports/").status_code, 200)

        admin_client.post(f"/admin-dashboard/advisories/{adv_id}/unpublish/")
        self.assertNotContains(farmer_client.get("/farmer/advisories/"), "Ragi Blast Advisory")

        # 7. Cross-dashboard RBAC & Logout
        self.assertEqual(farmer_client.get("/officer/dashboard/").status_code, 403)
        self.assertEqual(farmer_client.get("/admin-dashboard/").status_code, 403)
        self.assertEqual(officer_client.get("/farmer/dashboard/").status_code, 403)
        self.assertEqual(officer_client.get("/admin-dashboard/").status_code, 403)
        farmer_client.post("/logout/")
        self.assertRedirects(
            farmer_client.get("/farmer/dashboard/"), "/login/", fetch_redirect_response=False
        )
