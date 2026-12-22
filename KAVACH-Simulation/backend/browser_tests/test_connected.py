"""Optional live UI smoke test. Requires playwright and Chromium.
Run from project root: python backend/browser_tests/test_connected.py
Uses synthetic records, temporary SQLite and injected OTP delivery only.
"""

import os, sys, tempfile, threading, socket, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from playwright.sync_api import sync_playwright, expect
import uvicorn
from backend.app import create_app, uid, now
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
            with sync_playwright() as pw:
                exe = os.getenv("CHROMIUM_PATH")
                browser = pw.chromium.launch(
                    executable_path=exe if exe else None,
                    headless=True,
                    args=["--no-sandbox"],
                )
                context = browser.new_context()
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))

                def btn(name):
                    page.get_by_role("button", name=name, exact=True).click()

                def wait_button(name):
                    expect(
                        page.get_by_role("button", name=name, exact=True)
                    ).to_be_visible()

                def field(name, value):
                    page.locator('dialog [name="' + name + '"]').fill(str(value))

                def select(name, label=None, index=None):
                    page.locator('dialog [name="' + name + '"]').select_option(
                        label=label, index=index
                    )

                def save(name="Save"):
                    page.get_by_role("dialog").get_by_role(
                        "button", name=name, exact=True
                    ).click()
                    expect(page.get_by_role("dialog")).to_have_count(0, timeout=8000)
                    expect(page.locator("#workspace-content")).not_to_contain_text(
                        "Loading records…"
                    )

                def login(email):
                    page.goto(origin)
                    btn(
                        "Create account"
                        if email.startswith("farmer")
                        else "Sign in with OTP"
                    )
                    page.locator("#contact").fill(email)
                    btn("Send verification code")
                    expect(page.locator("#code")).to_be_visible()
                    page.locator("#code").fill(otp[email])
                    if email.startswith("farmer"):
                        page.locator("#password").fill("Local testing passphrase 123")
                        page.locator("#confirm_password").fill(
                            "Local testing passphrase 123"
                        )
                        page.locator("#verify-form").get_by_role(
                            "button", name="Create account", exact=True
                        ).click()
                    else:
                        btn("Verify and continue")
                    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
                    expect(page.locator("#workspace-content")).not_to_contain_text(
                        "Loading records…"
                    )

                # Pilot copy and shared-phone notice must be visible on mobile.
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(origin)
                expect(
                    page.get_by_text("One contact identifies one account.", exact=False)
                ).to_be_visible()
                expect(page.get_by_role("option", name="తెలుగు (Beta)")).to_have_count(1)
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                page.set_viewport_size({"width": 1280, "height": 900})
                login("admin@example.com")
                btn("Create organization")
                field("name", "Browser FPO")
                save()
                btn("Create programme")
                field("name", "Seed programme")
                field("season", "Rabi")
                field("geography", "AP")
                save("Save")
                btn("Pickup sites")
                btn("Add site")
                field("name", "Main desk")
                field("location", "Demo town")
                save()
                btn("Add slot")
                field("capacity", 30)
                save()
                btn("Offers")
                btn("Create offer")
                for name, value in {
                    "crop": "Groundnut",
                    "variety": "Demo",
                    "price": 100,
                    "eligibility": "Policy reviewed",
                    "proof": "Local records",
                    "channels": "Online or desk",
                    "shortage_terms": "Waitlist until verified",
                }.items():
                    field(name, value)
                page.locator("dialog fieldset input").check()
                save("Create draft")
                btn("Publish")
                expect(page.get_by_text("published", exact=True)).to_be_visible()
                # Farmer creates own booking via a separate session.
                btn("Sign out")
                login("farmer@example.com")
                btn("Request seed")
                field("area", "North")
                field("packs", 5)
                save("Submit request")
                btn("My requests")
                expect(page.get_by_text("Review pending", exact=True)).to_be_visible()
                btn("Sign out")
                # Existing contact throttles new OTP starts, so reuse authenticated context through a test-only session.
                # Need wait 60s for admin OTP; instead mint cookie via trusted fixture.
                import secrets, hmac, hashlib

                token = secrets.token_urlsafe(32)
                digest = hmac.new(
                    b"x" * 40, ("session\x1f" + token).encode(), hashlib.sha256
                ).hexdigest()
                with db.tx(True) as t:
                    admin = t.one(
                        "SELECT id FROM users WHERE contact=?", ("admin@example.com",)
                    )["id"]
                    t.execute(
                        "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
                        (digest, admin, now() + 3600, now()),
                    )
                context.add_cookies(
                    [{"name": "kavach_session", "value": token, "url": origin}]
                )
                page.goto(origin)
                expect(page.get_by_text("Connected")).to_be_visible()
                btn("Bookings")
                btn("Review")
                save()
                btn("Supply & stock")
                btn("Add commitment")
                field("supplier_ref", "Supplier A")
                field("qty", 10)
                field("cost", 10)
                save()
                btn("Confirm")
                field("reason", "Supplier confirmed")
                save("Confirm")
                btn("Record receipt")
                field("lot_ref", "Lot A")
                field("qty", 10)
                page.locator("dialog [name=verified]").check()
                save()
                btn("Allocation plans")
                btn("Review & approve plan")
                field("reason", "Verified stock available")
                save("Approve")
                btn("Bookings")
                btn("Reserve")
                page.locator("dialog [name=consent]").check()
                save()
                btn("Collection")
                btn("Record pickup")
                page.locator("dialog [name=physically_handed_over]").check()
                save("Record handover")
                btn("Overview")
                expect(page.get_by_text("Net collected", exact=True)).to_be_visible()
                with db.tx() as t:
                    assert (
                        t.one("SELECT SUM(qty) AS qty FROM pickup_issues")["qty"] == 5
                    )
                assert not errors, errors
                browser.close()
                print(
                    "PASS: real browser OTP, admin setup, farmer request, human review, supplier receipt, plan approval, reservation, pickup and persistent database outcome."
                )
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
