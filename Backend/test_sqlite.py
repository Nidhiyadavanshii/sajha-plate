import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path


_original_database_path = os.environ.get("DATABASE_PATH")
_bootstrap_directory = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(_bootstrap_directory.name) / "bootstrap.db")

from app import app, ensure_schema_and_admin

app.config.update(TESTING=True)


class SajhaPlateApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database_path = str(Path(self.directory.name) / "test.db")
        self.original_admin_password = os.environ.pop("ADMIN_INITIAL_PASSWORD", None)
        os.environ["DATABASE_PATH"] = self.database_path
        ensure_schema_and_admin()
        self.client = app.test_client()

    def tearDown(self):
        if self.original_admin_password is not None:
            os.environ["ADMIN_INITIAL_PASSWORD"] = self.original_admin_password
        self.directory.cleanup()

    @classmethod
    def tearDownClass(cls):
        if _original_database_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = _original_database_path
        _bootstrap_directory.cleanup()

    def assert_response(self, response, expected_status):
        self.assertEqual(
            response.status_code,
            expected_status,
            response.get_data(as_text=True),
        )
        return response.get_json()

    def login_admin(self, client=None):
        client = client or self.client
        data = self.assert_response(
            client.post(
                "/api/login",
                json={
                    "email": "admin@sajhaplate.org",
                    "password": "admin12345",
                },
            ),
            200,
        )
        return {"Authorization": f"Bearer {data['token']}"}

    def register_and_verify(self, role, email, admin_headers):
        guest_client = app.test_client()
        self.assert_response(
            guest_client.post(
                "/api/register",
                json={
                    "role": role,
                    "name": f"Test {role.title()}",
                    "organization": f"Test {role.title()} Organization",
                    "email": email,
                    "phone": "1234567890",
                    "area": "Gomti Nagar",
                    "password": "password123",
                },
            ),
            201,
        )

        users = self.assert_response(
            self.client.get("/api/admin/users", headers=admin_headers),
            200,
        )["users"]
        user = next(item for item in users if item["email"] == email)
        self.assert_response(
            self.client.patch(
                f"/api/admin/users/{user['id']}/status",
                json={"status": "verified"},
                headers=admin_headers,
            ),
            200,
        )

        user_client = app.test_client()
        login = self.assert_response(
            user_client.post(
                "/api/login",
                json={"email": email, "password": "password123"},
            ),
            200,
        )
        return user_client, {"Authorization": f"Bearer {login['token']}"}

    def test_schema_admin_auth_routes_and_cors(self):
        with closing(sqlite3.connect(self.database_path)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertTrue(
                {
                    "users",
                    "food_offers",
                    "food_needs",
                    "pickup_requests",
                    "donation_records",
                }.issubset(tables)
            )
            user_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(users)")
            }
            self.assertTrue(
                {
                    "id",
                    "role",
                    "name",
                    "organization",
                    "email",
                    "phone",
                    "area",
                    "password_hash",
                    "status",
                    "status_note",
                    "lat",
                    "lng",
                    "created_at",
                }.issubset(user_columns)
            )
            self.assertEqual(
                connection.execute(
                    "SELECT role, status FROM users WHERE email = ?",
                    ("admin@sajhaplate.org",),
                ).fetchone(),
                ("admin", "verified"),
            )

        self.assert_response(self.client.get("/api/health"), 200)
        admin_headers = self.login_admin()
        self.assert_response(self.client.get("/api/me", headers=admin_headers), 200)
        self.assert_response(self.client.post("/api/logout"), 200)
        self.assert_response(self.client.get("/api/offers"), 200)
        self.assert_response(self.client.get("/api/needs"), 200)
        self.assert_response(
            self.client.get("/api/requests", headers=admin_headers),
            200,
        )
        self.assert_response(self.client.get("/api/records"), 200)
        self.assert_response(
            self.client.get("/api/admin/overview", headers=admin_headers),
            200,
        )
        self.assert_response(
            self.client.get("/api/admin/users", headers=admin_headers),
            200,
        )

        response = self.client.options(
            "/api/register",
            headers={
                "Origin": "https://sajha-plate.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type, Authorization",
            },
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Origin"),
            "https://sajha-plate.example",
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Credentials"),
            "true",
        )

    def test_complete_donation_lifecycle(self):
        admin_headers = self.login_admin()
        donor, donor_headers = self.register_and_verify(
            "donor",
            "donor@example.test",
            admin_headers,
        )
        ngo, ngo_headers = self.register_and_verify(
            "ngo",
            "ngo@example.test",
            admin_headers,
        )

        ready_at = datetime.now() + timedelta(hours=1)
        pickup_deadline = datetime.now() + timedelta(hours=4)
        self.assert_response(
            donor.post(
                "/api/offers",
                json={
                    "title": "Surplus lunch",
                    "quantity": 12,
                    "unit": "kg",
                    "address": "1 Donation Street",
                    "readyAt": int(ready_at.timestamp() * 1000),
                    "pickupDeadline": int(pickup_deadline.timestamp() * 1000),
                },
                headers=donor_headers,
            ),
            201,
        )
        self.assert_response(
            ngo.post(
                "/api/needs",
                json={
                    "category": "Cooked meal",
                    "minQty": 1,
                    "maxQty": 20,
                    "unit": "kg",
                    "area": "Gomti Nagar",
                },
                headers=ngo_headers,
            ),
            201,
        )
        offer = self.assert_response(ngo.get("/api/offers"), 200)["offers"][0]
        self.assert_response(
            ngo.post(
                "/api/requests",
                json={"offerId": offer["id"], "message": "Please consider this donation."},
                headers=ngo_headers,
            ),
            201,
        )

        request_row = self.assert_response(
            donor.get("/api/requests", headers=donor_headers),
            200,
        )["requests"][0]
        approval = self.assert_response(
            donor.patch(
                f"/api/requests/{request_row['id']}/approve",
                headers=donor_headers,
            ),
            200,
        )
        self.assert_response(
            ngo.patch(
                f"/api/requests/{request_row['id']}/handover",
                json={
                    "code": approval["pickupCode"],
                    "qty": 10,
                    "unit": "kg",
                    "notes": "Received safely",
                    "greeting": "Thank you",
                },
                headers=ngo_headers,
            ),
            200,
        )
        completion = self.assert_response(
            donor.patch(
                f"/api/requests/{request_row['id']}/complete",
                headers=donor_headers,
            ),
            200,
        )
        records = self.assert_response(
            app.test_client().get("/api/records"),
            200,
        )["records"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], completion["recordId"])
        self.assertEqual(records[0]["quantity"], 10)

    def test_offer_edit_and_cancellation_and_request_decisions(self):
        admin_headers = self.login_admin()
        donor, donor_headers = self.register_and_verify(
            "donor",
            "donor@example.test",
            admin_headers,
        )
        ngo, ngo_headers = self.register_and_verify(
            "ngo",
            "ngo@example.test",
            admin_headers,
        )

        def create_offer(title):
            self.assert_response(
                donor.post(
                    "/api/offers",
                    json={
                        "title": title,
                        "quantity": 8,
                        "unit": "kg",
                        "address": "1 Donation Street",
                    },
                    headers=donor_headers,
                ),
                201,
            )
            offers = self.assert_response(
                donor.get("/api/offers", headers=donor_headers),
                200,
            )["offers"]
            return next(offer for offer in offers if offer["title"] == title)

        editable_offer = create_offer("Editable surplus")
        self.assert_response(
            donor.put(
                f"/api/offers/{editable_offer['id']}",
                json={
                    "title": "Updated surplus",
                    "quantity": 6,
                    "unit": "kg",
                    "address": "2 Donation Street",
                },
                headers=donor_headers,
            ),
            200,
        )
        updated_offers = self.assert_response(
            donor.get("/api/offers", headers=donor_headers),
            200,
        )["offers"]
        self.assertTrue(
            any(offer["id"] == editable_offer["id"] and offer["title"] == "Updated surplus"
                for offer in updated_offers)
        )
        self.assert_response(
            donor.patch(
                f"/api/offers/{editable_offer['id']}/cancel",
                headers=donor_headers,
            ),
            200,
        )

        cancelled_request_offer = create_offer("Request to cancel")
        self.assert_response(
            ngo.post(
                "/api/requests",
                json={"offerId": cancelled_request_offer["id"]},
                headers=ngo_headers,
            ),
            201,
        )
        requests = self.assert_response(
            ngo.get("/api/requests", headers=ngo_headers),
            200,
        )["requests"]
        cancelled_request = next(
            request
            for request in requests
            if request["offerId"] == cancelled_request_offer["id"]
        )
        self.assert_response(
            ngo.patch(
                f"/api/requests/{cancelled_request['id']}/cancel",
                headers=ngo_headers,
            ),
            200,
        )

        declined_request_offer = create_offer("Request to decline")
        self.assert_response(
            ngo.post(
                "/api/requests",
                json={"offerId": declined_request_offer["id"]},
                headers=ngo_headers,
            ),
            201,
        )
        requests = self.assert_response(
            donor.get("/api/requests", headers=donor_headers),
            200,
        )["requests"]
        declined_request = next(
            request
            for request in requests
            if request["offerId"] == declined_request_offer["id"]
        )
        self.assert_response(
            donor.patch(
                f"/api/requests/{declined_request['id']}/decline",
                headers=donor_headers,
            ),
            200,
        )

    def test_migrates_users_table_without_id(self):
        legacy_path = str(Path(self.directory.name) / "legacy.db")
        with closing(sqlite3.connect(legacy_path)) as connection:
            with connection:
                connection.execute(
                    """CREATE TABLE users (
                        role TEXT,
                        name TEXT,
                        organization TEXT,
                        email TEXT,
                        phone TEXT,
                        area TEXT,
                        password_hash TEXT,
                        status TEXT
                    )"""
                )
                connection.execute(
                    """INSERT INTO users
                       (role, name, organization, email, phone, area, password_hash, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        "donor",
                        "Legacy Donor",
                        "Legacy Organization",
                        "legacy@example.test",
                        "1234567890",
                        "Gomti Nagar",
                        "legacy-hash",
                        "pending",
                    ),
                )

        os.environ["DATABASE_PATH"] = legacy_path
        ensure_schema_and_admin()
        with closing(sqlite3.connect(legacy_path)) as connection:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(users)")
            }
            self.assertTrue(
                {
                    "id",
                    "role",
                    "name",
                    "organization",
                    "email",
                    "phone",
                    "area",
                    "password_hash",
                    "status",
                    "status_note",
                    "lat",
                    "lng",
                    "created_at",
                }.issubset(columns)
            )
            migrated_user = connection.execute(
                "SELECT role, email FROM users WHERE email = ?",
                ("legacy@example.test",),
            ).fetchone()
            self.assertEqual(migrated_user, ("donor", "legacy@example.test"))

    def test_admin_initial_password_can_be_configured(self):
        configured_path = str(Path(self.directory.name) / "configured-admin.db")
        original_database_path = os.environ.get("DATABASE_PATH")
        original_admin_password = os.environ.get("ADMIN_INITIAL_PASSWORD")
        os.environ["DATABASE_PATH"] = configured_path
        os.environ["ADMIN_INITIAL_PASSWORD"] = "deployment-admin-password"
        try:
            ensure_schema_and_admin()
            self.assert_response(
                self.client.post(
                    "/api/login",
                    json={
                        "email": "admin@sajhaplate.org",
                        "password": "deployment-admin-password",
                    },
                ),
                200,
            )
        finally:
            if original_database_path is None:
                os.environ.pop("DATABASE_PATH", None)
            else:
                os.environ["DATABASE_PATH"] = original_database_path
            if original_admin_password is None:
                os.environ.pop("ADMIN_INITIAL_PASSWORD", None)
            else:
                os.environ["ADMIN_INITIAL_PASSWORD"] = original_admin_password


if __name__ == "__main__":
    unittest.main()
