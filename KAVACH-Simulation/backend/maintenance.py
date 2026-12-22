"""Periodic authentication record retention; safe across multiple workers."""

import asyncio
import logging
import time


def cleanup_auth(db):
    timestamp = int(time.time())
    with db.tx(True) as t:
        # Serialize against OTP and password rate updates. Both locks are
        # transaction scoped on PostgreSQL and SQLite serializes writers.
        t.lock("auth-send")
        t.lock("password-rate")
        t.execute("DELETE FROM challenges WHERE expires_at<?", (timestamp - 86400,))
        t.execute("DELETE FROM sessions WHERE expires_at<=?", (timestamp,))
        t.execute("DELETE FROM rate_events WHERE created_at<?", (timestamp - 86400,))


async def cleanup_loop(db, interval):
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(cleanup_auth, db)
        except Exception:
            logging.getLogger("kavach").exception(
                "Scheduled auth cleanup failed; will retry"
            )
