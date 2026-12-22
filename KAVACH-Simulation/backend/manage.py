"""Trusted CLI. Run only from an authorized server shell."""

import argparse
from .config import Settings
from .db import DB
from .maintenance import cleanup_auth
from .app import uid, now, clean_contact, audit


def main():
    parser = argparse.ArgumentParser(description="KAVACH administration")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("migrate")
    admin = sub.add_parser("bootstrap-admin")
    admin.add_argument("--email", required=True)
    sub.add_parser("cleanup-auth")
    args = parser.parse_args()
    settings = Settings.from_env()
    db = DB(settings.database_url)
    db.migrate()
    if args.action == "migrate":
        print("Schema versions 1, 2 and 3 ready")
        return
    if args.action == "bootstrap-admin":
        contact = clean_contact("email", args.email)
        with db.tx(True) as t:
            t.lock("auth-send")
            if t.one("SELECT id FROM users WHERE role='admin'"):
                raise SystemExit("Admin already exists; bootstrap is disabled")
            if t.one("SELECT id FROM users WHERE contact=?", (contact,)):
                raise SystemExit("Contact already exists; refusing automatic elevation")
            id = uid()
            t.execute(
                "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                (id, contact, "email", "admin", now()),
            )
            audit(t, None, None, "admin_bootstrapped", id)
        print("Admin provisioned; verify the email by OTP before access.")
    elif args.action == "cleanup-auth":
        cleanup_auth(db)
        print("Expired authentication records cleaned up")


if __name__ == "__main__":
    main()
