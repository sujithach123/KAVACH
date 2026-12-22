from backend.tests.db_fixture import test_database
import unittest, tempfile, secrets
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app, uid, now, business_date
from backend.config import Settings


def event():
    return secrets.token_hex(16)


class OperationsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.test_url = self.enterContext(
            test_database("sqlite:///" + str(Path(self.tmp.name) / "ops.db"))
        )
        self.otp = {}
        self.app = create_app(
            Settings(self.test_url, b"x" * 40, public_origin="http://testserver"),
            lambda c, a, o: self.otp.update({a: o}),
        )
        self.c = TestClient(self.app)
        self.c.__enter__()
        with self.app.state.db.tx(True) as t:
            self.org = uid()
            t.execute(
                "INSERT INTO organizations(id,name,created_at) VALUES(?,?,?)",
                (self.org, "Demo FPO", now()),
            )
            self.users = {}
            for name, role in [
                ("op", "operator"),
                ("pickup", "operator"),
                ("review", "operator"),
                ("sponsor", "sponsor"),
            ]:
                self.users[name] = uid()
                t.execute(
                    "INSERT INTO users(id,contact,channel,role,org_id,created_at) VALUES(?,?,?,?,?,?)",
                    (
                        self.users[name],
                        name + "@example.com",
                        "email",
                        role,
                        self.org,
                        now(),
                    ),
                )
        self.h = self.login(self.c, "op")
        self.day = business_date().isoformat()
        self.pid = self.post(
            "/api/v2/organizations/" + self.org + "/programmes",
            {"name": "Nivar seed", "season": "Rabi", "geography": "AP"},
            201,
        )["id"]
        self.base = "/api/v2/programmes/" + self.pid
        self.site = self.post(
            "/sites", {"name": "North desk", "location": "North"}, 201
        )["id"]
        self.site2 = self.post(
            "/sites", {"name": "South desk", "location": "South"}, 201
        )["id"]
        self.slot = self.post(
            "/slots",
            {
                "site_id": self.site,
                "day": self.day,
                "start_time": "09:00",
                "end_time": "12:00",
                "capacity": 50,
            },
            201,
        )["id"]
        self.terms = {
            "crop": "Groundnut",
            "variety": "Demo",
            "pack_kg": 10,
            "price_paise": 45000,
            "eligibility": "Review required",
            "proof": "Local records",
            "channels": "Desk or web",
            "shortage_terms": "Wait for confirmation",
            "booking_cutoff": self.day,
            "delivery_cutoff": self.day,
            "site_ids": [self.site, self.site2],
        }
        self.offer = self.post("/offers", self.terms, 201)
        self.oid = self.offer["id"]
        self.o = "/offers/" + self.oid
        self.post(self.o + "/publish", {})

    def tearDown(self):
        self.c.__exit__(None, None, None)
        self.tmp.cleanup()

    def login(self, c, n):
        e = n + "@example.com"
        r = c.post("/api/v1/auth/otp/start", json={"contact": e, "channel": "email"})
        self.assertEqual(r.status_code, 202, r.text)
        r = c.post(
            "/api/v1/auth/otp/verify",
            json={"challenge_id": r.json()["challenge_id"], "code": self.otp[e]},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return {"X-CSRF-Token": r.json()["csrf_token"]}

    def post(self, url, b, status=200, c=None, h=None):
        r = (c or self.c).post(
            url if url.startswith("/api/") else self.base + url,
            json=b,
            headers=h or self.h,
        )
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def get(self, url, c=None, status=200):
        r = (c or self.c).get(self.base + url)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def booking(self, ref, packs, barrier="None", existing=False):
        r = self.post(
            self.o + "/bookings",
            {
                "site_id": self.site,
                "area": "North",
                "packs": packs,
                "barrier": barrier,
                "participant_ref": ref,
                "existing_commitment": existing,
            },
            201,
        )
        if not existing:
            self.post(
                "/bookings/" + r["id"] + "/review",
                {"status": "eligible", "reason_code": "approved_policy"},
            )
        return r["id"]

    def commit(self, qty, route="ordinary", fid=None, confirmed=True):
        c = self.post(
            self.o + "/commitments",
            {
                "supplier_ref": "Supplier A",
                "route": route,
                "funding_id": fid,
                "qty": qty,
                "unit_cost_paise": 100,
                "promised_date": self.day,
            },
            201,
        )["id"]
        if confirmed:
            self.post("/commitments/" + c + "/confirm", {"reason": "Vendor confirmed"})
        return c

    def receive(self, c, qty, event_key=None):
        b = {
            "site_id": self.site,
            "lot_ref": "Lot A",
            "qty": qty,
            "received_date": self.day,
            "verified": True,
            "event_key": event_key or event(),
        }
        return self.post("/commitments/" + c + "/receipts", b, 201), b

    def approve(self, route="ordinary"):
        s = self.post(self.o + "/snapshots", {}, 201)
        return self.post(
            "/snapshots/" + s["id"] + "/approve",
            {"route": route, "reason": "Reviewed plan"},
            201,
        )["id"]

    def reserve(self, bid, lid, qty, did=None, status=201):
        return self.post(
            "/bookings/" + bid + "/reservations",
            {
                "lot_id": lid,
                "slot_id": self.slot,
                "qty": qty,
                "consent": True,
                "event_key": event(),
                "decision_id": did,
            },
            status,
        )

    def test_full_lifecycle(self):
        protected = self.booking("existing", 10, existing=True)
        ordinary = self.booking("ordinary", 20)
        subsidy = self.booking("subsidy", 20, "Affordability")
        f = self.post(
            self.o + "/funding",
            {"sponsor_ref": "Foundation", "ceiling_packs": 15, "ceiling_paise": 1600},
            201,
        )["id"]
        sc = self.commit(15, "sponsored", f, False)
        self.post("/commitments/" + sc + "/confirm", {"reason": "Not yet funded"}, 409)
        self.post("/funding/" + f + "/approve", {"reason": "Approved budget"})
        self.post("/commitments/" + sc + "/confirm", {"reason": "Vendor confirmed"})
        oc = self.commit(30)
        self.assertEqual(self.get(self.o + "/plan")["combined_feasible"], 0)
        ol, receipt = self.receive(oc, 30)
        ol = ol["id"]
        self.assertEqual(
            self.post("/commitments/" + oc + "/receipts", receipt, 201)["id"], ol
        )
        self.post("/commitments/" + oc + "/receipts", {**receipt, "qty": 31}, 409)
        sl = self.receive(sc, 15)[0]["id"]
        self.assertEqual(self.get(self.o + "/plan")["combined_feasible"], 35)
        self.reserve(protected, ol, 10)
        d = self.approve("combined")
        self.reserve(ordinary, ol, 21, d, 409)
        r = self.reserve(ordinary, ol, 20, d)
        self.reserve(subsidy, sl, 15, d)
        self.assertEqual(self.get("/stock")[0]["free"], 0)
        hand = {
            "reservation_id": r["id"],
            "qty": 12,
            "occurred_day": self.day,
            "physically_handed_over": True,
            "event_key": event(),
        }
        first = self.post("/offline-sync", {"events": [hand]})["issues"][0]
        self.assertEqual(
            self.post("/offline-sync", {"events": [hand]})["issues"][0], first
        )
        self.post("/offline-sync", {"events": [{**hand, "qty": 13}]}, 409)
        self.post(
            "/issues/" + first["id"] + "/returns",
            {
                "qty": 2,
                "reason": "Verified reusable",
                "reusable": True,
                "event_key": event(),
            },
        )
        self.post(
            "/bookings/" + ordinary + "/cancel",
            {"reason": "Farmer cancelled remaining"},
        )
        self.post(
            "/expenses",
            {
                "commitment_id": sc,
                "funding_id": f,
                "category": "seed_purchase",
                "amount_paise": 1500,
                "reference": "Invoice A",
                "event_key": event(),
            },
            201,
        )
        self.post(
            "/expenses",
            {
                "funding_id": f,
                "category": "transport",
                "amount_paise": 101,
                "reference": "Invoice B",
                "event_key": event(),
            },
            409,
        )
        report = self.get("/report")
        self.assertEqual(
            (
                report["issued"],
                report["returned"],
                report["net_collected"],
                report["actual_expense_paise"],
            ),
            (12, 2, 10, 1500),
        )

    def test_reconciliation_and_stale_plan(self):
        b = self.booking("new", 10)
        c = self.commit(20)
        l = self.receive(c, 20)[0]["id"]
        snap = self.post(self.o + "/snapshots", {}, 201)
        self.post(
            "/stock/" + l + "/transfer",
            {
                "site_id": self.site2,
                "qty": 5,
                "reason": "Move stock",
                "event_key": event(),
            },
        )
        self.post(
            "/snapshots/" + snap["id"] + "/approve",
            {"route": "ordinary", "reason": "Old plan"},
            409,
        )
        d = self.approve()
        r = self.reserve(b, l, 10, d)
        count = self.post(
            "/stock/" + l + "/counts", {"counted": 12, "note": "Physical recount"}, 201
        )
        self.assertEqual(count["status"], "open")
        self.assertEqual(self.get(self.o + "/plan")["combined_feasible"], 0)
        body = {
            "reservation_id": r["id"],
            "qty": 1,
            "occurred_day": self.day,
            "physically_handed_over": True,
            "event_key": event(),
        }
        self.post("/issues", body, 409)
        self.post(
            "/reconciliations/" + count["id"] + "/resolve",
            {"counted": 9, "note": "Below reserved stock"},
            409,
        )
        self.post(
            "/reconciliations/" + count["id"] + "/resolve",
            {"counted": 12, "note": "Verified shortage"},
        )
        self.post("/issues", body, 201)

    def test_permission_scope_and_versioning(self):
        pickup = TestClient(self.app)
        ph = self.login(pickup, "pickup")
        sponsor = TestClient(self.app)
        sh = self.login(sponsor, "sponsor")
        self.post(
            "/memberships",
            {"user_id": self.users["pickup"], "role": "pickup", "site_id": self.site},
            201,
        )
        self.post(
            "/memberships", {"user_id": self.users["sponsor"], "role": "reporter"}, 201
        )
        self.get("/sites/" + self.site2 + "/register", pickup, 403)
        self.get("/sites/" + self.site + "/register", pickup)
        self.get("/bookings", sponsor, 403)
        self.assertTrue(self.get("/report", sponsor)["suppressed"])
        self.post("/sites", {"name": "Denied", "location": "Denied"}, 403, pickup, ph)
        b = self.booking("oldbooking", 10)
        l = self.receive(self.commit(20), 20)[0]["id"]
        new = self.post(
            "/offers",
            {**self.terms, "family_id": self.offer["family_id"], "price_paise": 50000},
            201,
        )
        self.post("/offers/" + new["id"] + "/publish", {})
        self.assertEqual(
            next(x for x in self.get("/offers") if x["id"] == self.oid)["price_paise"],
            45000,
        )
        d = self.approve()
        self.reserve(b, l, 10, d)

    def test_atomic_offline_and_concurrent_allocation(self):
        from concurrent.futures import ThreadPoolExecutor

        b1 = self.booking("participant1", 10)
        b2 = self.booking("participant2", 10)
        l = self.receive(self.commit(10), 10)[0]["id"]
        d = self.approve()
        cookie = self.c.cookies.get("kavach_session")

        def send(bid):
            c = TestClient(self.app)
            c.cookies.set("kavach_session", cookie)
            return c.post(
                self.base + "/bookings/" + bid + "/reservations",
                headers=self.h,
                json={
                    "lot_id": l,
                    "slot_id": self.slot,
                    "qty": 10,
                    "consent": True,
                    "event_key": event(),
                    "decision_id": d,
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            rs = list(pool.map(send, [b1, b2]))
        self.assertEqual(sorted(r.status_code for r in rs), [201, 409])
        r = next(r.json() for r in rs if r.status_code == 201)
        hand = {
            "reservation_id": r["id"],
            "qty": 5,
            "occurred_day": self.day,
            "physically_handed_over": True,
            "event_key": event(),
        }
        self.post(
            "/offline-sync",
            {"events": [hand, {**hand, "qty": 6, "event_key": event()}]},
            409,
        )
        self.assertEqual(self.get("/report")["issued"], 0)
        self.post("/offline-sync", {"events": [hand]})
        self.assertEqual(self.get("/report")["issued"], 5)
        self.post("/slots/" + self.slot + "/close", {"reason": "Too early"}, 409)
        self.post(
            "/reservations/" + r["id"] + "/release",
            {"qty": 5, "reason": "Farmer declined", "event_key": event()},
        )
        self.post("/slots/" + self.slot + "/close", {"reason": "Finished shift"})
        self.post(self.o + "/close", {})
        self.post("/close", {"reason": "Season completed"})
        self.post("/sites", {"name": "After closure", "location": "AP"}, 409)
        self.assertTrue(
            any(x["event"] == "v2.programme_closed" for x in self.get("/audit"))
        )

    def test_farmer_isolation(self):
        f = TestClient(self.app)
        fh = self.login(f, "farmer")
        f2 = TestClient(self.app)
        fh2 = self.login(f2, "farmer2")
        body = {"site_id": self.site, "area": "North", "packs": 4, "barrier": "None"}
        b = self.post(self.o + "/bookings", body, 201, f, fh)
        self.post(self.o + "/bookings", body, 409, f, fh)
        self.booking("household-farmer-a", 2)
        self.booking("household-farmer-b", 2)
        self.post(
            self.o + "/bookings", {**body, "existing_commitment": True}, 403, f2, fh2
        )
        self.get("/bookings/" + b["id"] + "/updates", f2, 404)
        self.get("/bookings", f, 404)
        self.assertEqual(len(f.get("/api/v2/bookings/mine").json()), 1)
        self.assertEqual(f2.get("/api/v2/bookings/mine").json(), [])


if __name__ == "__main__":
    unittest.main()
