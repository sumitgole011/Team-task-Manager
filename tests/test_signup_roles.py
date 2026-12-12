"""Regression tests for public registration privileges.

Run: python -m unittest discover -s tests -v
"""
import unittest
from unittest.mock import patch

from test_support import app, db, User


class SignupRoleTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        with app.app_context():
            db.drop_all()
            db.create_all()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.session.remove()
            db.engine.dispose()

    def test_api_signup_cannot_grant_admin(self):
        response = self.client.post("/api/auth/signup", json={
            "name": "Example User",
            "email": "example@example.test",
            "password": "safe-password-123",
            "role": "Admin",
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["role"], "Member")
        with app.app_context():
            self.assertEqual(User.query.filter_by(email="example@example.test").one().role, "Member")

    def test_auth_api_rejects_non_object_json(self):
        for endpoint in ('login', 'signup'):
            for body in ('[]', '[1]', 'null', '{'):
                with self.subTest(endpoint=endpoint, body=body):
                    response = self.client.post(
                        f'/api/auth/{endpoint}', data=body, content_type='application/json'
                    )
                    self.assertEqual(response.status_code, 400)

    def test_signup_rejects_identity_fields_longer_than_database_columns(self):
        valid = {"name": "Example", "email": "example@example.test", "password": "secret"}
        for field, oversized, expected in (
            ("name", "x" * 81, "Name must be 80 characters or fewer."),
            ("email", "x" * 255 + "@example.test", "Email must be 120 characters or fewer."),
        ):
            with self.subTest(field=field):
                payload = {**valid, field: oversized}
                api = self.client.post("/api/auth/signup", json=payload)
                self.assertEqual(api.status_code, 422)
                self.assertEqual(api.json["error"], expected)
                form = self.client.post("/signup", data=payload)
                self.assertEqual(form.status_code, 200)
                self.assertIn(expected.encode(), form.data)
        with app.app_context():
            self.assertEqual(User.query.count(), 0)

    def test_signup_handles_a_duplicate_discovered_during_commit(self):
        data = {"name": "Original", "email": "duplicate@example.test", "password": "secret"}
        self.assertEqual(self.client.post("/api/auth/signup", json=data).status_code, 201)
        self.client.post("/api/auth/logout")
        query_class = User.query_class
        real_first = query_class.first
        for path in ("/api/auth/signup", "/signup"):
            with self.subTest(path=path):
                def miss_first_lookup(query):
                    query_class.first = real_first
                    return None

                with patch.object(query_class, "first", autospec=True, side_effect=miss_first_lookup):
                    response = self.client.post(path, data={**data, "name": "Duplicate"})
                self.assertEqual(response.status_code, 422 if path.startswith("/api/") else 200)
                self.assertIn(b"Email already exists.", response.data)
                with self.client.session_transaction() as session:
                    self.assertNotIn("user_id", session)

        self.assertEqual(self.client.post("/api/auth/signup", json={
            **data, "email": "new@example.test",
        }).status_code, 201)
        with app.app_context():
            self.assertEqual(User.query.filter_by(email=data["email"]).one().name, "Original")

    def test_signup_rejects_non_string_credentials(self):
        for field in ('name', 'email', 'password'):
            data = {'name': 'Example', 'email': 'example@example.test', 'password': 'secret'}
            data[field] = None
            with self.subTest(field=field):
                response = self.client.post('/api/auth/signup', json=data)
                self.assertEqual(response.status_code, 422)

    def test_login_rejects_non_string_credentials(self):
        data = {'name': 'Example', 'email': 'example@example.test', 'password': 'secret'}
        self.assertEqual(self.client.post('/api/auth/signup', data=data).status_code, 201)
        self.client.post('/api/auth/logout')
        for payload in ({'email': None}, {'email': data['email'], 'password': []}):
            with self.subTest(payload=payload):
                response = self.client.post('/api/auth/login', json=payload)
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post('/api/auth/login', data=data).status_code, 200)

    def test_form_signup_cannot_grant_admin(self):
        response = self.client.post("/signup", data={
            "name": "Form User",
            "email": "form@example.test",
            "password": "safe-password-123",
            "role": "Admin",
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(User.query.filter_by(email="form@example.test").one().role, "Member")

    def test_public_signup_page_does_not_offer_admin_role(self):
        response = self.client.get("/signup")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'<option>Admin</option>', response.data)


if __name__ == "__main__":
    unittest.main()

