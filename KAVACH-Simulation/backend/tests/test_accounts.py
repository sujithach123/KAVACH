from backend.tests.db_fixture import test_database
import unittest, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app, uid, now
from backend.config import Settings
from backend.languages import LANGUAGES
from backend.operations_models import Booking


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.test_url = self.enterContext(
            test_database("sqlite:///" + str(Path(self.tmp.name) / "accounts.db"))
        )
        self.otp = {}
        self.app = create_app(
            Settings(self.test_url, b"a" * 40, public_origin="http://testserver"),
            lambda c, a, o: self.otp.update({a: o}),
        )
        self.c = TestClient(self.app)
        self.c.__enter__()
        self.db = self.app.state.db

    def tearDown(self):
        self.c.__exit__(None, None, None)
        self.tmp.cleanup()

    def start(self, email, client=None):
        c = client or self.c
        r = c.post(
            "/api/v1/auth/otp/start", json={"channel": "email", "contact": email}
        )
        self.assertEqual(r.status_code, 202, r.text)
        return r.json()["challenge_id"]

    def register(
        self, email="farmer@example.com", password="Passphrase for testing 123"
    ):
        cid = self.start(email)
        body = {
            "challenge_id": cid,
            "code": self.otp[email],
            "password": password,
            "intent": "register",
            "language": "hi",
        }
        r = self.c.post("/api/v1/auth/password/setup", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json(), body

    def test_register_login_reset_and_session_revocation(self):
        password = "Passphrase for testing 123"
        reg, body = self.register(password=password)
        aid = reg["user"]["id"]
        self.assertEqual(reg["user"]["language"], "hi")
        self.assertNotIn("password_hash", str(reg))
        self.assertEqual(
            self.c.post("/api/v1/auth/password/setup", json=body).status_code, 400
        )
        with self.db.tx() as t:
            h = t.one(
                "SELECT password_hash FROM account_credentials WHERE user_id=?", (aid,)
            )["password_hash"]
            self.assertTrue(h.startswith("scrypt-v1$"))
            self.assertNotIn(password, h)
        other = TestClient(self.app)
        self.assertEqual(
            other.post(
                "/api/v1/auth/password/login",
                json={
                    "channel": "email",
                    "contact": "farmer@example.com",
                    "password": "wrong",
                },
            ).status_code,
            401,
        )
        r = other.post(
            "/api/v1/auth/password/login",
            json={
                "channel": "email",
                "contact": "farmer@example.com",
                "password": password,
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["id"], aid)
        # Advance rate event beyond cooldown in temporary test fixture only.
        with self.db.tx(True) as t:
            t.execute("UPDATE rate_events SET created_at=?", (now() - 3700,))
        cid = self.start("farmer@example.com")
        updated = "A longer replacement phrase 456"
        r = self.c.post(
            "/api/v1/auth/password/setup",
            json={
                "challenge_id": cid,
                "code": self.otp["farmer@example.com"],
                "password": updated,
                "intent": "reset",
                "language": "ur",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(other.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(
            other.post(
                "/api/v1/auth/password/login",
                json={
                    "channel": "email",
                    "contact": "farmer@example.com",
                    "password": password,
                },
            ).status_code,
            401,
        )
        self.assertEqual(
            other.post(
                "/api/v1/auth/password/login",
                json={
                    "channel": "email",
                    "contact": "farmer@example.com",
                    "password": updated,
                },
            ).status_code,
            200,
        )

    def test_otp_signin_does_not_create_account_and_staff_protected(self):
        cid = self.start("unknown@example.com")
        r = self.c.post(
            "/api/v1/auth/otp/verify",
            json={
                "challenge_id": cid,
                "code": self.otp["unknown@example.com"],
                "existing_only": True,
            },
        )
        self.assertEqual(r.status_code, 400)
        with self.db.tx(True) as t:
            self.assertIsNone(
                t.one("SELECT id FROM users WHERE contact=?", ("unknown@example.com",))
            )
            t.execute(
                "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                (uid(), "staff@example.com", "email", "admin", now()),
            )
        cid = self.start("staff@example.com")
        r = self.c.post(
            "/api/v1/auth/password/setup",
            json={
                "challenge_id": cid,
                "code": self.otp["staff@example.com"],
                "password": "Long passphrase 12345",
                "intent": "reset",
                "language": "en",
            },
        )
        self.assertEqual(r.status_code, 400)
        with self.db.tx() as t:
            self.assertEqual(
                t.one("SELECT COUNT(*) AS n FROM account_credentials")["n"], 0
            )

    def test_all_language_preferences_and_booking_validation(self):
        reg, _ = self.register()
        headers = {"X-CSRF-Token": reg["csrf_token"]}
        self.assertEqual(len(LANGUAGES), 23)
        for language in LANGUAGES:
            r = self.c.put(
                "/api/v1/auth/language", json={"language": language}, headers=headers
            )
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(
                self.c.get("/api/v1/auth/me").json()["user"]["language"], language
            )
            self.assertEqual(
                Booking(
                    site_id="s",
                    area="Village",
                    packs=1,
                    barrier="None",
                    language=language,
                ).language,
                language,
            )
        self.assertEqual(
            self.c.put(
                "/api/v1/auth/language", json={"language": "xx"}, headers=headers
            ).status_code,
            422,
        )
        self.assertEqual(
            self.c.put("/api/v1/auth/language", json={"language": "ta"}).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
