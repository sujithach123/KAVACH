from backend.tests.db_fixture import test_database
import tempfile, unittest, dataclasses
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app, uid, now
from backend.config import Settings


class APITest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.test_url = self.enterContext(
            test_database("sqlite:///" + str(Path(self.tmp.name) / "test.sqlite3"))
        )
        self.settings = Settings(
            self.test_url, b"a" * 40, public_origin="http://testserver"
        )
        self.otp = {}
        self.app = create_app(
            self.settings,
            lambda channel, contact, code: self.otp.update({contact: code}),
        )
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.db = self.app.state.db
        with self.db.tx(True) as t:
            self.admin_id = uid()
            t.execute(
                "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                (self.admin_id, "admin@example.com", "email", "admin", now()),
            )

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def start(self, email, client=None):
        c = client or self.client
        r = c.post(
            "/api/v1/auth/otp/start", json={"channel": "email", "contact": email}
        )
        self.assertEqual(r.status_code, 202, r.text)
        return r.json()["challenge_id"]

    def login(self, email, client=None):
        c = client or self.client
        cid = self.start(email, c)
        r = c.post(
            "/api/v1/auth/otp/verify",
            json={"challenge_id": cid, "code": self.otp[email]},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return {"X-CSRF-Token": r.json()["csrf_token"]}

    def ok(self, r, status=200):
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def test_auth_replay_resend_csrf(self):
        cid = self.start("farmer@example.com")
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/start",
                json={"channel": "email", "contact": "farmer@example.com"},
            ).status_code,
            429,
        )
        code = self.otp["farmer@example.com"]
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/verify",
                json={
                    "challenge_id": cid,
                    "code": "999999" if code != "999999" else "000000",
                },
            ).status_code,
            400,
        )
        r = self.client.post(
            "/api/v1/auth/otp/verify", json={"challenge_id": cid, "code": code}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("kavach_session", r.text)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertEqual(r.json()["user"]["role"], "farmer")
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/verify", json={"challenge_id": cid, "code": code}
            ).status_code,
            400,
        )
        self.assertEqual(self.client.post("/api/v1/auth/logout").status_code, 403)
        self.ok(
            self.client.post(
                "/api/v1/auth/logout", headers={"X-CSRF-Token": r.json()["csrf_token"]}
            )
        )
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_otp_lockout_expiry(self):
        cid = self.start("lock@example.com")
        code = self.otp["lock@example.com"]
        wrong = "123456" if code != "123456" else "654321"
        for _ in range(5):
            self.assertEqual(
                self.client.post(
                    "/api/v1/auth/otp/verify", json={"challenge_id": cid, "code": wrong}
                ).status_code,
                400,
            )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/verify", json={"challenge_id": cid, "code": code}
            ).status_code,
            400,
        )
        cid = self.start("expired@example.com")
        with self.db.tx(True) as t:
            t.execute("UPDATE challenges SET expires_at=? WHERE id=?", (now() - 1, cid))
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/verify",
                json={"challenge_id": cid, "code": self.otp["expired@example.com"]},
            ).status_code,
            400,
        )

    def test_provider_failure(self):
        app = create_app(
            dataclasses.replace(self.settings),
            lambda *_: (_ for _ in ()).throw(RuntimeError("provider failure")),
        )
        with TestClient(app) as c:
            r = c.post(
                "/api/v1/auth/otp/start",
                json={"channel": "email", "contact": "fail@example.com"},
            )
            self.assertEqual(r.status_code, 503)
            self.assertNotIn("provider failure", r.text)
        with self.db.tx() as t:
            self.assertEqual(
                t.one(
                    "SELECT consumed FROM challenges WHERE contact=?",
                    ("fail@example.com",),
                )["consumed"],
                1,
            )

    def test_simulation(self):
        self.assertEqual(self.client.get("/api/v1/simulation").json()["added"], 1884)
        self.assertEqual(
            self.client.get("/api/v1/simulation?recovery=25&capacity=50").json()[
                "added"
            ],
            939,
        )
        self.assertEqual(
            self.client.get("/api/v1/simulation?recovery=101").status_code, 422
        )

    def test_connected_ui_and_headers(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("KAVACH", r.text)
        self.assertIn("script-src 'self'", r.headers["content-security-policy"])
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)
        self.assertIn("/assets/fonts.css", r.text)
        self.assertEqual(self.client.get("/assets/fonts.css").status_code, 200)
        for name in ["plex-regular.woff", "telugu-bold.woff", "arabic-regular.woff"]:
            font = self.client.get("/assets/fonts/" + name)
            self.assertEqual(font.status_code, 200)
            self.assertEqual(font.content[:4], b"wOFF")
            self.assertEqual(font.headers["content-type"], "font/woff")
        self.assertEqual(
            self.client.get("/assets/fonts/not-found.woff").status_code, 404
        )
        self.assertEqual(
            self.client.get("/assets/fonts/IBM-Plex-OFL.txt").status_code, 404
        )
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        self.assertEqual(self.client.get("/prototype").status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/simulation").headers["cache-control"], "no-store"
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/otp/start",
                json={"channel": "email", "contact": "test@example.com"},
                headers={"Origin": "https://other.example"},
            ).status_code,
            403,
        )

    def test_production_fail_closed(self):
        with self.assertRaises(RuntimeError):
            create_app(dataclasses.replace(self.settings, environment="production"))


if __name__ == "__main__":
    unittest.main()
