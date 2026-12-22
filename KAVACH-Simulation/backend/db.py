"""Small SQL adapter; the dev SQLite and production PostgreSQL use the same schema.
All mutating operations use serialized scope locks and database transactions.
"""

from contextlib import contextmanager
import sqlite3, hashlib
from .operations_schema import SCHEMA_V2

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS organizations (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, contact TEXT NOT NULL UNIQUE, channel TEXT NOT NULL CHECK(channel IN ('email','sms')),
 role TEXT NOT NULL CHECK(role IN ('farmer','operator','sponsor','admin')),
 org_id TEXT REFERENCES organizations(id), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), created_at BIGINT NOT NULL,
 CHECK((role IN ('operator','sponsor') AND org_id IS NOT NULL) OR (role IN ('admin','farmer') AND org_id IS NULL))
);
CREATE TABLE IF NOT EXISTS challenges (
 id TEXT PRIMARY KEY, contact TEXT NOT NULL, channel TEXT NOT NULL, digest TEXT NOT NULL,
 expires_at BIGINT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, consumed INTEGER NOT NULL DEFAULT 0,
 created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS challenges_contact_idx ON challenges(contact,created_at);
CREATE TABLE IF NOT EXISTS rate_events (
 scope TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_events_idx ON rate_events(scope,created_at);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 expires_at BIGINT NOT NULL, created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS session_user_idx ON sessions(user_id);
CREATE TABLE IF NOT EXISTS offers (
 id TEXT PRIMARY KEY, org_id TEXT NOT NULL REFERENCES organizations(id),
 crop TEXT NOT NULL, variety TEXT NOT NULL, pack_kg INTEGER NOT NULL CHECK(pack_kg>0),
 price_paise BIGINT NOT NULL CHECK(price_paise>=0), location TEXT NOT NULL, eligibility TEXT NOT NULL,
 proof TEXT NOT NULL, cutoff TEXT NOT NULL, published INTEGER NOT NULL CHECK(published IN (0,1)),
 ordinary_stock INTEGER NOT NULL DEFAULT 0 CHECK(ordinary_stock>=0),
 protected_stock INTEGER NOT NULL DEFAULT 0 CHECK(protected_stock>=0),
 sponsored_stock INTEGER NOT NULL DEFAULT 0 CHECK(sponsored_stock>=0),
 funded_limit INTEGER NOT NULL DEFAULT 0 CHECK(funded_limit>=0),
 pickup_capacity INTEGER NOT NULL DEFAULT 0 CHECK(pickup_capacity>=0),
 delivery_date TEXT NOT NULL, pickup_date TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 CHECK(protected_stock<=ordinary_stock)
);
CREATE INDEX IF NOT EXISTS offer_org_idx ON offers(org_id);
CREATE TABLE IF NOT EXISTS requests (
 id TEXT PRIMARY KEY, offer_id TEXT NOT NULL REFERENCES offers(id), user_id TEXT NOT NULL REFERENCES users(id),
 area TEXT NOT NULL, packs INTEGER NOT NULL CHECK(packs>0), barrier TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','eligible','ineligible')),
 review_reason TEXT, reviewed_by TEXT REFERENCES users(id),
 ordinary_reserved INTEGER NOT NULL DEFAULT 0 CHECK(ordinary_reserved>=0),
 sponsor_reserved INTEGER NOT NULL DEFAULT 0 CHECK(sponsor_reserved>=0),
 issued INTEGER NOT NULL DEFAULT 0 CHECK(issued>=0),
 created_at BIGINT NOT NULL, CHECK(ordinary_reserved+sponsor_reserved<=packs), CHECK(issued<=ordinary_reserved+sponsor_reserved), UNIQUE(offer_id,user_id)
);
CREATE INDEX IF NOT EXISTS requests_offer_idx ON requests(offer_id);
CREATE INDEX IF NOT EXISTS requests_user_idx ON requests(user_id);
CREATE TABLE IF NOT EXISTS plans (
 id TEXT PRIMARY KEY, offer_id TEXT NOT NULL REFERENCES offers(id), approved_by TEXT NOT NULL REFERENCES users(id),
 route TEXT NOT NULL CHECK(route IN ('ordinary','combined')), revision INTEGER NOT NULL,
 limit_packs INTEGER NOT NULL CHECK(limit_packs>0), used INTEGER NOT NULL DEFAULT 0 CHECK(used>=0 AND used<=limit_packs),
 approved_at BIGINT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1))
);
CREATE INDEX IF NOT EXISTS plans_offer_idx ON plans(offer_id,active);
CREATE TABLE IF NOT EXISTS reservations (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id), plan_id TEXT NOT NULL REFERENCES plans(id),
 qty INTEGER NOT NULL CHECK(qty>0), route TEXT NOT NULL CHECK(route IN ('ordinary','sponsored')),
 operator_id TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, idempotency_key TEXT NOT NULL,
 UNIQUE(request_id,idempotency_key)
);
CREATE TABLE IF NOT EXISTS issues (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id), qty INTEGER NOT NULL CHECK(qty>0),
 collection_date TEXT NOT NULL, timely INTEGER NOT NULL CHECK(timely IN (0,1)), operator_id TEXT NOT NULL REFERENCES users(id),
 created_at BIGINT NOT NULL, idempotency_key TEXT NOT NULL, UNIQUE(request_id,idempotency_key)
);
CREATE TABLE IF NOT EXISTS audit (
 id TEXT PRIMARY KEY, org_id TEXT REFERENCES organizations(id), actor_id TEXT REFERENCES users(id),
 event TEXT NOT NULL, resource_id TEXT NOT NULL, details TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_org_idx ON audit(org_id,created_at);
"""

SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS account_credentials (
 user_id TEXT PRIMARY KEY REFERENCES users(id), password_hash TEXT NOT NULL, updated_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_preferences (
 user_id TEXT PRIMARY KEY REFERENCES users(id), language TEXT NOT NULL, updated_at BIGINT NOT NULL
);
"""


class DB:
    def __init__(self, url):
        self.url = url
        self.pg = url.startswith(("postgres://", "postgresql://"))
        if not self.pg and not url.startswith("sqlite:///"):
            raise ValueError("Unsupported DATABASE_URL")
        self.path = url[len("sqlite:///") :] if not self.pg else None
        if self.path == ":memory:":
            raise ValueError("Use a file-backed test database")

    def connect(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5)
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        return c

    @contextmanager
    def tx(self, write=False):
        c = self.connect()
        try:
            if not self.pg:
                c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield Transaction(c, self.pg)
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def migrate(self):
        if not self.pg:
            c = self.connect()
            try:
                c.execute("PRAGMA journal_mode=WAL")
            finally:
                c.close()
        with self.tx(True) as t:
            t.lock("schema")
            for sql in (SCHEMA + SCHEMA_V2 + SCHEMA_V3).split(";"):
                if sql.strip():
                    t.execute(sql)
            t.execute(
                "INSERT INTO schema_version(version) VALUES(1) ON CONFLICT(version) DO NOTHING"
            )
            t.execute(
                "INSERT INTO schema_version(version) VALUES(2) ON CONFLICT(version) DO NOTHING"
            )
            t.execute(
                "INSERT INTO schema_version(version) VALUES(3) ON CONFLICT(version) DO NOTHING"
            )
            versions = t.all("SELECT version FROM schema_version ORDER BY version")
            if [x["version"] for x in versions] != [1, 2, 3]:
                raise RuntimeError("Unknown schema version")


class Transaction:
    def __init__(self, c, pg):
        self.c = c
        self.pg = pg

    def execute(self, sql, params=()):
        return self.c.execute(sql.replace("?", "%s") if self.pg else sql, params)

    def one(self, sql, params=()):
        r = self.execute(sql, params).fetchone()
        return dict(r) if r is not None else None

    def all(self, sql, params=()):
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    def lock(self, key):
        if self.pg:
            lock_id = int.from_bytes(
                hashlib.sha256(key.encode()).digest()[:8], "big", signed=True
            )
            self.execute("SELECT pg_advisory_xact_lock(?)", (lock_id,))
