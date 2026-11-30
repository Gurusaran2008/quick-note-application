import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

from werkzeug.security import check_password_hash, generate_password_hash

import app as quick_notes


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "test.db")
        self.original_database = quick_notes.app.config.get(
            "DATABASE", quick_notes.DATABASE
        )
        self.original_testing = quick_notes.app.config.get("TESTING")
        self.original_secret = quick_notes.app.config.get("SECRET_KEY")
        quick_notes.app.config.update(
            DATABASE=self.database_path,
            TESTING=True,
            SECRET_KEY="test-session-secret",
        )
        quick_notes.init_db()
        self.client = quick_notes.app.test_client()

    def tearDown(self):
        quick_notes.app.config["DATABASE"] = self.original_database
        quick_notes.app.config["TESTING"] = self.original_testing
        quick_notes.app.config["SECRET_KEY"] = self.original_secret
        self.temp_dir.cleanup()

    def register(self, client, username, password="aB3!xY7q"):
        return client.post(
            "/api/auth/register",
            json={"username": username, "password": password},
        )

    def test_notes_api_requires_authentication(self):
        self.assertEqual(self.client.get("/api/notes").status_code, 401)
        self.assertEqual(
            self.client.post("/api/notes", json={"content": "Private"}).status_code,
            401,
        )
        self.assertEqual(self.client.put("/api/notes/1", json={}).status_code, 401)
        self.assertEqual(self.client.delete("/api/notes/1").status_code, 401)

    def test_registration_hashes_password_and_login_is_case_insensitive(self):
        response = self.register(self.client, "Alice_123")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["user"]["username"], "alice_123")

        with closing(sqlite3.connect(self.database_path)) as db:
            password_hash = db.execute(
                "SELECT password_hash FROM users WHERE username = ?",
                ("alice_123",),
            ).fetchone()[0]
        self.assertNotEqual(password_hash, "aB3!xY7q")
        self.assertTrue(check_password_hash(password_hash, "aB3!xY7q"))

        other_client = quick_notes.app.test_client()
        response = other_client.post(
            "/api/auth/login",
            json={"username": "ALICE_123", "password": "aB3!xY7q"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["user"]["username"], "alice_123")

    def test_registration_and_login_accept_email_addresses(self):
        response = self.register(self.client, "Alice.Example@gmail.com")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["user"]["username"], "alice.example@gmail.com")

        other_client = quick_notes.app.test_client()
        response = other_client.post(
            "/api/auth/login",
            json={"username": "ALICE.EXAMPLE@GMAIL.COM", "password": "aB3!xY7q"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["user"]["username"], "alice.example@gmail.com")

    def test_registration_rejects_malformed_email(self):
        response = self.register(self.client, "not-an-email")
        self.assertEqual(response.status_code, 400)

    def test_login_without_registered_account_returns_authentication_error(self):
        response = self.client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "aB3!xY7q"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["error"], "Invalid username or password.")

    def test_registration_rejects_bad_input_and_duplicate_username(self):
        invalid = self.register(self.client, "ab", "short")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.register(self.client, "alice", "short12").status_code, 400)
        self.assertEqual(
            self.register(self.client, "alice", "longpass1").status_code, 400
        )

        self.assertEqual(self.register(self.client, "Alice").status_code, 201)
        duplicate_client = quick_notes.app.test_client()
        duplicate = self.register(duplicate_client, "ALICE")
        self.assertEqual(duplicate.status_code, 409)

    def test_existing_longer_passwords_can_still_log_in(self):
        with closing(sqlite3.connect(self.database_path)) as db:
            db.execute(
                """
                INSERT INTO users (username, password_hash, created_at)
                VALUES (?, ?, ?)
                """,
                ("legacy", generate_password_hash("legacy-password-123"), "2026-01-01"),
            )
            db.commit()

        response = self.client.post(
            "/api/auth/login",
            json={"username": "legacy", "password": "legacy-password-123"},
        )
        self.assertEqual(response.status_code, 200)

    def test_users_cannot_read_or_change_each_others_notes(self):
        self.register(self.client, "alice")
        note = self.client.post(
            "/api/notes",
            json={"title": "Alice's note", "content": "Private to Alice"},
        ).json

        other_client = quick_notes.app.test_client()
        self.register(other_client, "bob")
        self.assertEqual(other_client.get("/api/notes").json["total"], 0)
        self.assertEqual(
            other_client.put(
                f"/api/notes/{note['id']}",
                json={"content": "Changed by Bob"},
            ).status_code,
            404,
        )
        self.assertEqual(
            other_client.delete(f"/api/notes/{note['id']}").status_code,
            404,
        )

        self.assertEqual(
            self.client.get("/api/notes").json["notes"][0]["content"],
            "Private to Alice",
        )

    def test_logout_clears_session(self):
        self.register(self.client, "alice")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/notes").status_code, 401)

    def test_existing_unowned_notes_remain_private_after_migration(self):
        legacy_path = os.path.join(self.temp_dir.name, "legacy.db")
        with closing(sqlite3.connect(legacy_path)) as db:
            db.execute(
                """
                CREATE TABLE notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.commit()
            db.execute(
                """
                INSERT INTO notes (title, content, created_at, updated_at)
                VALUES ('Legacy', 'Unassigned note', '2026-01-01', '2026-01-01')
                """
            )
            db.commit()

        quick_notes.app.config["DATABASE"] = legacy_path
        quick_notes.init_db()
        self.register(self.client, "alice")
        self.assertEqual(self.client.get("/api/notes").json["total"], 0)

        with closing(sqlite3.connect(legacy_path)) as db:
            owner_id = db.execute("SELECT owner_id FROM notes").fetchone()[0]
            remaining = db.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
        self.assertIsNone(owner_id)
        self.assertEqual(remaining, 1)


if __name__ == "__main__":
    unittest.main()
