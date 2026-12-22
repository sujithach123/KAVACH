import dataclasses
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from backend.app import create_app, now, uid
from backend.config import Settings
from backend.tests.db_fixture import test_database


class PilotSecurityTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        url = self.enterContext(
            test_database("sqlite:///" + str(Path(tmp) / "security.db"))
        )
        self.settings = Settings(
            url,
            b"z" * 40,
            public_origin="http://testserver",
            trusted_proxy_ips=("10.0.0.1",),
            auth_cleanup_interval=1,
        )
        self.otp = {}
        self.app = create_app(
            self.settings, lambda ch, c, code: self.otp.update({c: code})
        )
        self.c = self.enterContext(TestClient(self.app, client=("198.51.100.1", 12345)))
        self.db = self.app.state.db
        contact = "farmer@example.com"
        self.password = "A sufficiently long test password"
        challenge = self.c.post(
            "/api/v1/auth/otp/start", json={"channel": "email", "contact": contact}
        ).json()["challenge_id"]
        r = self.c.post(
            "/api/v1/auth/password/setup",
            json={
                "challenge_id": challenge,
                "code": self.otp[contact],
                "password": self.password,
                "intent": "register",
                "language": "en",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.user = r.json()["user"]["id"]

    def login(self, client, password, forwarded=None):
        return client.post(
            "/api/v1/auth/password/login",
            json={
                "channel": "email",
                "contact": "farmer@example.com",
                "password": password,
            },
            headers={"X-Forwarded-For": forwarded} if forwarded else {},
        )

    def test_stranger_cannot_use_eight_attempts_to_lock_other_ip(self):
        attacker = TestClient(self.app, client=("198.51.100.2", 12345))
        for _ in range(8):
            self.assertEqual(self.login(attacker, "wrong").status_code, 401)
        self.assertEqual(self.login(attacker, self.password).status_code, 429)
        self.assertEqual(self.login(self.c, self.password).status_code, 200)

    def test_trusted_proxy_separates_clients_and_untrusted_cannot_spoof(self):
        proxy = TestClient(self.app, client=("10.0.0.1", 12345))
        for _ in range(8):
            self.assertEqual(
                self.login(proxy, "wrong", "203.0.113.10").status_code, 401
            )
        self.assertEqual(
            self.login(proxy, self.password, "203.0.113.10").status_code, 429
        )
        self.assertEqual(
            self.login(proxy, self.password, "203.0.113.11").status_code, 200
        )
        stranger = TestClient(self.app, client=("198.51.100.3", 12345))
        for i in range(8):
            self.assertEqual(
                self.login(stranger, "wrong", f"203.0.113.{i + 30}").status_code, 401
            )
        self.assertEqual(
            self.login(stranger, self.password, "203.0.113.99").status_code, 429
        )

    def test_proxy_config_rejects_wildcard(self):
        with self.assertRaises(RuntimeError):
            dataclasses.replace(self.settings, trusted_proxy_ips=("*",)).validate()

    def test_removed_routes_not_in_openapi(self):
        paths = self.app.openapi()["paths"]
        self.assertFalse(
            any(
                path.startswith(("/api/v1/offers", "/api/v1/requests"))
                or path.endswith(("/offers", "/audit"))
                and path.startswith("/api/v1/")
                for path in paths
            )
        )
        self.assertEqual(self.c.get("/api/v1/offers").status_code, 404)
        self.assertIn("/api/v2/programmes/{pid}/offers", paths)

    def test_scheduled_cleanup_retains_live_records(self):
        with self.db.tx(True) as t:
            t.execute(
                "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
                ("expired", self.user, now() - 5, now() - 100),
            )
            t.execute(
                "INSERT INTO rate_events(scope,created_at) VALUES(?,?)",
                ("old", now() - 90000),
            )
            t.execute(
                "INSERT INTO rate_events(scope,created_at) VALUES(?,?)",
                ("recent", now()),
            )
            t.execute(
                "INSERT INTO challenges(id,contact,channel,digest,expires_at,created_at) VALUES(?,?,?,?,?,?)",
                (
                    uid(),
                    "expired@example.com",
                    "email",
                    "digest",
                    now() - 90000,
                    now() - 90100,
                ),
            )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with self.db.tx() as t:
                if not t.one(
                    "SELECT token_hash FROM sessions WHERE token_hash='expired'"
                ):
                    break
            time.sleep(0.1)
        with self.db.tx() as t:
            self.assertIsNone(
                t.one("SELECT token_hash FROM sessions WHERE token_hash='expired'")
            )
            self.assertIsNone(t.one("SELECT scope FROM rate_events WHERE scope='old'"))
            self.assertIsNotNone(
                t.one("SELECT scope FROM rate_events WHERE scope='recent'")
            )
            self.assertIsNone(
                t.one("SELECT id FROM challenges WHERE contact='expired@example.com'")
            )
        self.assertEqual(self.c.get("/api/v1/auth/me").status_code, 200)

    def test_contact_cap_is_looser_but_finite(self):
        # Populate the distributed-attempt cap without performing costly hashing.
        import hashlib, hmac

        scope = hmac.new(
            self.settings.secret,
            b"password-contact-v2\x1ffarmer@example.com",
            hashlib.sha256,
        ).hexdigest()
        with self.db.tx(True) as t:
            for _ in range(64):
                t.execute(
                    "INSERT INTO rate_events(scope,created_at) VALUES(?,?)",
                    (scope, now()),
                )
        self.assertEqual(self.login(self.c, self.password).status_code, 429)
