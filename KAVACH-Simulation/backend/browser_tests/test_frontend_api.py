"""Run JS frontend renderers and real mutation handlers against a temporary live API."""

import os, sys, tempfile, threading, socket, time, subprocess, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import httpx, uvicorn
from backend.app import create_app, uid, now, business_date
from backend.config import Settings
from backend.db import DB


def main():
    with tempfile.TemporaryDirectory() as td:
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        origin = f"http://127.0.0.1:{port}"
        url = "sqlite:///" + td + "/test.db"
        db = DB(url)
        db.migrate()
        otp = {}
        with db.tx(True) as t:
            t.execute(
                "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                (uid(), "admin@example.com", "email", "admin", now()),
            )
        app = create_app(
            Settings(url, b"x" * 40, public_origin=origin),
            lambda ch, contact, code: otp.update({contact: code}),
        )
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                log_level="warning",
                proxy_headers=False,
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started

            def login(email):
                c = httpx.Client(base_url=origin, trust_env=False)
                r = c.post(
                    "/api/v1/auth/otp/start",
                    json={"channel": "email", "contact": email},
                )
                r.raise_for_status()
                r = c.post(
                    "/api/v1/auth/otp/verify",
                    json={"challenge_id": r.json()["challenge_id"], "code": otp[email]},
                )
                r.raise_for_status()
                c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
                return c

            c = login("admin@example.com")
            f = login("farmer@example.com")

            def post(p, b, client=c):
                r = client.post(p, json=b)
                assert r.is_success, (p, r.text)
                return r.json()

            org = post("/api/v1/organizations", {"name": "Browser FPO"})["id"]
            pid = post(
                "/api/v2/organizations/" + org + "/programmes",
                {"name": "Seed programme", "season": "Rabi", "geography": "AP"},
            )["id"]
            base = "/api/v2/programmes/" + pid
            site = post(
                base + "/sites", {"name": "Main desk", "location": "Demo town"}
            )["id"]
            day = business_date().isoformat()
            post(
                base + "/slots",
                {
                    "site_id": site,
                    "day": day,
                    "start_time": "09:00",
                    "end_time": "12:00",
                    "capacity": 30,
                },
            )
            oid = post(
                base + "/offers",
                {
                    "crop": "Groundnut",
                    "variety": "Demo",
                    "pack_kg": 10,
                    "price_paise": 10000,
                    "eligibility": "Reviewed policy",
                    "proof": "Local records",
                    "channels": "Online or desk",
                    "shortage_terms": "Waitlist",
                    "booking_cutoff": day,
                    "delivery_cutoff": day,
                    "site_ids": [site],
                },
            )["id"]
            o = base + "/offers/" + oid
            post(o + "/publish", {})
            post(
                o + "/bookings",
                {"site_id": site, "area": "North", "packs": 5, "barrier": "None"},
                f,
            )
            cid = post(
                o + "/commitments",
                {
                    "supplier_ref": "Supplier A",
                    "route": "ordinary",
                    "qty": 10,
                    "unit_cost_paise": 1000,
                    "promised_date": day,
                },
            )["id"]
            post(base + "/commitments/" + cid + "/confirm", {"reason": "Confirmed"})
            post(
                base + "/commitments/" + cid + "/receipts",
                {
                    "site_id": site,
                    "lot_ref": "Lot A",
                    "qty": 10,
                    "received_date": day,
                    "verified": True,
                    "event_key": uid(),
                },
            )
            env = {
                **os.environ,
                "KAVACH_TEST_CONFIG": json.dumps(
                    {
                        "origin": origin,
                        "session": c.cookies["kavach_session"],
                        "farmerSession": f.cookies["kavach_session"],
                    }
                ),
            }
            subprocess.run(
                ["node", "backend/browser_tests/connected_api.cjs"],
                cwd=Path(__file__).resolve().parents[2],
                env=env,
                check=True,
                timeout=30,
            )
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
