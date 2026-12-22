"""Authoritative programme/offer/physical-stock ledger API (v2).
All writes serialize within a programme and validate live constraints.
"""

from datetime import datetime
from zoneinfo import ZoneInfo
import time, uuid, json, hashlib
from fastapi import HTTPException


def fail(code, msg):
    raise HTTPException(code, msg)


def key():
    return str(uuid.uuid4())


def now():
    return int(time.time())


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def j(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"))


def one(t, sql, p=()):
    return t.one(sql, p)


def scalar(t, sql, p=()):
    return t.one(sql, p)["n"]


def get(t, table, id):
    # table comes exclusively from constant strings in this module
    r = t.one(f"SELECT * FROM {table} WHERE id=?", (id,))
    if not r:
        fail(404, "Record not found")
    return r


def same(r, pid):
    if r["programme_id"] != pid:
        fail(404, "Record not found")
    return r


def programme(t, pid, actor, roles=(), site=None, write=False):
    # Advisory locks are per-programme; every v2 mutation takes it.
    t.lock("programme:" + pid)
    p = get(t, "programmes", pid)
    if actor["role"] != "admin":
        if actor["org_id"] != p["org_id"]:
            fail(404, "Programme not found")
        m = t.all(
            "SELECT role,site_id FROM programme_memberships WHERE programme_id=? AND user_id=? AND active=1",
            (pid, actor["id"]),
        )
        allowed = any(
            x["role"] in roles
            and (x["role"] != "pickup" or site is None or x["site_id"] == site)
            for x in m
        )
        if not allowed:
            fail(403, "Programme permission denied")
    if write and p["status"] != "active":
        fail(409, "Programme is closed")
    return p


def audit(t, p, actor, event, rid, detail=None):
    t.execute(
        "INSERT INTO audit(id,org_id,actor_id,event,resource_id,details,created_at) VALUES(?,?,?,?,?,?,?)",
        (key(), p["org_id"], actor["id"], "v2." + event, rid, j(detail or {}), now()),
    )


def changed(t, pid):
    t.execute("UPDATE programmes SET revision=revision+1 WHERE id=?", (pid,))
    t.execute(
        "UPDATE decision_records SET active=0 WHERE programme_id=? AND active=1", (pid,)
    )


def update(t, bid, kind, msg):
    t.execute(
        "INSERT INTO booking_updates(id,booking_id,kind,message,created_at) VALUES(?,?,?,?,?)",
        (key(), bid, kind, msg, now()),
    )


def idempotent(t, pid, event, kind, body):
    # Lock cross-programme keys too, preventing a raw UNIQUE failure on collision.
    t.lock("event:" + event)
    digest = hashlib.sha256(j(body).encode()).hexdigest()
    old = t.one("SELECT * FROM operation_events WHERE event_key=?", (event,))
    if old:
        if (
            old["programme_id"] != pid
            or old["kind"] != kind
            or old["fingerprint"] != digest
        ):
            fail(409, "Event reference already used for different data")
        return json.loads(old["result"]), digest
    return None, digest


def record_event(t, pid, event, kind, digest, result):
    t.execute(
        "INSERT INTO operation_events(event_key,programme_id,kind,fingerprint,result) VALUES(?,?,?,?,?)",
        (event, pid, kind, digest, j(result)),
    )
    return result


def event_body(body, **extra):
    return {**body.model_dump(mode="json"), **extra}


def lot_position(t, lot):
    onhand = scalar(
        t,
        "SELECT COALESCE(SUM(qty),0) AS n FROM stock_movements WHERE lot_id=?",
        (lot["id"],),
    )
    outstanding = scalar(
        t,
        "SELECT COALESCE(SUM(qty-issued-released),0) AS n FROM lot_reservations WHERE lot_id=?",
        (lot["id"],),
    )
    hold = bool(
        t.one(
            "SELECT id FROM reconciliation_records WHERE lot_id=? AND status='open'",
            (lot["id"],),
        )
    )
    return {
        "on_hand": onhand,
        "outstanding": outstanding,
        "free": max(0, onhand - outstanding) if lot["released"] and not hold else 0,
        "reconciliation_hold": hold,
    }


def movement(t, pid, lot_id, kind, qty, ref, reason, actor):
    t.execute(
        "INSERT INTO stock_movements(id,programme_id,lot_id,kind,qty,reference_id,reason,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (key(), pid, lot_id, kind, qty, ref, reason, actor["id"], now()),
    )


def slot_free(t, slot):
    used = scalar(
        t,
        "SELECT COALESCE(SUM(qty-released),0) AS n FROM lot_reservations WHERE slot_id=?",
        (slot["id"],),
    )
    return max(0, slot["capacity"] - used)


def booking_position(t, b):
    r = t.one(
        "SELECT COALESCE(SUM(qty),0) AS reserved,COALESCE(SUM(issued),0) AS issued,COALESCE(SUM(released),0) AS released FROM lot_reservations WHERE booking_id=?",
        (b["id"],),
    )
    r["returned"] = scalar(
        t,
        "SELECT COALESCE(SUM(pr.qty),0) AS n FROM pickup_returns pr JOIN pickup_issues pi ON pi.id=pr.issue_id JOIN lot_reservations lr ON lr.id=pi.reservation_id WHERE lr.booking_id=?",
        (b["id"],),
    )
    r["net_collected"] = r["issued"] - r["returned"]
    r["outstanding"] = r["reserved"] - r["issued"] - r["released"]
    r["unreserved"] = max(0, b["packs"] - (r["reserved"] - r["released"]))
    if b["cancelled"]:
        status = "cancelled"
    elif b["review_status"] == "pending":
        status = "review_pending"
    elif b["review_status"] == "ineligible":
        status = "ineligible"
    elif r["issued"] == b["packs"]:
        status = "returned" if r["returned"] else "collected"
    elif r["issued"] > 0:
        status = "partially_collected"
    elif r["outstanding"]:
        status = "ready_for_pickup"
    else:
        status = "waitlisted"
    return {**r, "status": status}


def booking_view(t, b, private=False):
    ret = {
        k: b[k]
        for k in (
            "id",
            "programme_id",
            "offer_id",
            "site_id",
            "area",
            "packs",
            "barrier",
            "language",
            "source",
            "review_status",
            "cancelled",
        )
    }
    if private:
        ret.update(
            participant_ref=b["participant_ref"],
            contact_preference=b["contact_preference"],
        )
    ret["pickup_reservations"] = t.all(
        "SELECT r.id,r.qty,r.issued,r.released,r.expires_day,s.day,s.start_time,s.end_time,ps.name AS site_name,ps.location FROM lot_reservations r JOIN pickup_slots s ON s.id=r.slot_id JOIN pickup_sites ps ON ps.id=s.site_id WHERE r.booking_id=?",
        (b["id"],),
    )
    return {**ret, **booking_position(t, b)}


def lot_offer(t, lot):
    return get(t, "supplier_commitments", lot["commitment_id"])


def get_offer(t, pid, oid):
    return same(get(t, "offer_versions", oid), pid)


def allowed_site(t, offer_id, site_id):
    if not t.one(
        "SELECT site_id FROM offer_sites WHERE offer_id=? AND site_id=?",
        (offer_id, site_id),
    ):
        fail(409, "Site not included in offer terms")


def stock_for_offer(t, oid, site):
    rows = t.all(
        "SELECT l.*,c.route FROM stock_lots l JOIN supplier_commitments c ON l.commitment_id=c.id WHERE c.offer_id=? AND l.site_id=?",
        (oid, site),
    )
    return {
        route: sum(lot_position(t, r)["free"] for r in rows if r["route"] == route)
        for route in ("ordinary", "sponsored")
    }


def site_capacity(t, oid, site, cutoff):
    rows = t.all(
        "SELECT * FROM pickup_slots WHERE site_id=? AND status='open' AND day>=? AND day<=?",
        (site, today(), cutoff),
    )
    return sum(slot_free(t, s) for s in rows)


def protected_demand(t, oid, site):
    return sum(
        booking_position(t, b)["unreserved"]
        for b in t.all(
            "SELECT * FROM operator_bookings WHERE offer_id=? AND site_id=? AND source='existing' AND review_status='eligible' AND cancelled=0",
            (oid, site),
        )
    )


def calculate(t, p, o):
    """Site-specific bounded capacities; expected inbound supply is never treated as received."""
    site_ids = [
        r["site_id"]
        for r in t.all("SELECT site_id FROM offer_sites WHERE offer_id=?", (o["id"],))
    ]
    rows = []
    for site in site_ids:
        site_row = get(t, "pickup_sites", site)
        stock = stock_for_offer(t, o["id"], site)
        slots = (
            site_capacity(t, o["id"], site, o["delivery_cutoff"])
            if site_row["active"]
            else 0
        )
        protected = protected_demand(t, o["id"], site)
        ordinary = max(0, stock["ordinary"] - protected)
        remaining_slots = max(0, slots - protected)
        b = t.all(
            "SELECT * FROM operator_bookings WHERE offer_id=? AND site_id=? AND source<>'existing' AND review_status='eligible' AND cancelled=0",
            (o["id"], site),
        )
        normal = sum(
            booking_position(t, r)["unreserved"]
            for r in b
            if r["barrier"] != "Affordability"
        )
        sponsored = sum(
            booking_position(t, r)["unreserved"]
            for r in b
            if r["barrier"] == "Affordability"
        )
        n = min(normal, ordinary, remaining_slots)
        combined = min(
            remaining_slots, min(normal, ordinary) + min(sponsored, stock["sponsored"])
        )
        rows.append(
            dict(
                site_id=site,
                protected_waiting=protected,
                ordinary_free=ordinary,
                sponsored_free=stock["sponsored"],
                capacity=remaining_slots,
                ordinary_demand=normal,
                sponsored_demand=sponsored,
                ordinary_feasible=n,
                combined_feasible=combined,
            )
        )
    commits = t.all(
        "SELECT * FROM supplier_commitments WHERE offer_id=? AND status='confirmed'",
        (o["id"],),
    )
    expected = []
    for c in commits:
        received = scalar(
            t,
            "SELECT COALESCE(SUM(m.qty),0) AS n FROM stock_movements m JOIN stock_lots l ON l.id=m.lot_id WHERE l.commitment_id=? AND m.kind='receipt'",
            (c["id"],),
        )
        expected.append(
            {
                "id": c["id"],
                "remaining_inbound": max(0, c["qty"] - received),
                "promised_date": c["promised_date"],
                "late": c["promised_date"] > o["delivery_cutoff"],
                "cost_paise": c["qty"] * c["unit_cost_paise"],
            }
        )
    demand = sum(r["ordinary_demand"] + r["sponsored_demand"] for r in rows)
    combined = sum(r["combined_feasible"] for r in rows)
    return {
        "revision": p["revision"],
        "sites": rows,
        "eligible_unreserved_new": demand,
        "ordinary_feasible": sum(r["ordinary_feasible"] for r in rows),
        "combined_feasible": combined,
        "unresolved": demand - combined,
        "expected_supply": expected,
        "protected_waiting": sum(r["protected_waiting"] for r in rows),
        "cutoff": o["delivery_cutoff"],
        "interpretation": "Verified physical stock and site slots only; expected inbound is advisory.",
    }


def staff(actor):
    if actor["role"] not in ("admin", "operator"):
        fail(403, "Operator or admin required")


def release_qty(t, p, actor, r, qty, reason, event):
    if qty > r["qty"] - r["issued"] - r["released"]:
        fail(409, "Release exceeds outstanding reservation")
    t.execute(
        "UPDATE lot_reservations SET released=released+? WHERE id=?", (qty, r["id"])
    )
    t.execute(
        "INSERT INTO reservation_releases(id,reservation_id,qty,reason,actor_id,created_at,event_key) VALUES(?,?,?,?,?,?,?)",
        (key(), r["id"], qty, reason, actor["id"], now(), event),
    )
    update(t, r["booking_id"], "released", "Reservation released.")
    audit(t, p, actor, "reservation_released", r["id"], {"qty": qty, "reason": reason})


def handover(t, pid, b, actor, offline):
    r = same(get(t, "lot_reservations", b.reservation_id), pid)
    s = get(t, "pickup_slots", r["slot_id"])
    p = programme(t, pid, actor, ("supervisor", "pickup"), s["site_id"], True)
    old, d = idempotent(t, pid, b.event_key, "issue", event_body(b))
    if old:
        return old
    day = b.occurred_day.isoformat()
    l = get(t, "stock_lots", r["lot_id"])
    bk = get(t, "operator_bookings", r["booking_id"])
    o = get_offer(t, pid, bk["offer_id"])
    pos = lot_position(t, l)
    if (
        day > today()
        or day < s["day"]
        or not b.physically_handed_over
        or b.qty > r["qty"] - r["issued"] - r["released"]
        or bk["cancelled"]
        or not l["released"]
        or pos["reconciliation_hold"]
        or pos["on_hand"] < b.qty
    ):
        fail(
            409,
            "Physical handover, valid date and outstanding verified reservation required",
        )
    if day > r["expires_day"]:
        programme(t, pid, actor, ("supervisor",), write=True)
        if not b.late_reason:
            fail(422, "Supervisor late-issue reason required")
    iid = key()
    t.execute(
        "INSERT INTO pickup_issues(id,programme_id,reservation_id,qty,occurred_day,recorded_at,timely,actor_id,event_key,offline) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            iid,
            pid,
            r["id"],
            b.qty,
            day,
            now(),
            int(day <= o["delivery_cutoff"]),
            actor["id"],
            b.event_key,
            int(offline),
        ),
    )
    t.execute(
        "UPDATE lot_reservations SET issued=issued+? WHERE id=?", (b.qty, r["id"])
    )
    movement(
        t,
        pid,
        l["id"],
        "issue",
        -b.qty,
        iid,
        b.late_reason or "Physical handover",
        actor,
    )
    update(t, bk["id"], "issued", "Physical collection recorded.")
    audit(t, p, actor, "pickup_issued", iid, {"qty": b.qty, "offline": offline})
    return record_event(t, pid, b.event_key, "issue", d, get(t, "pickup_issues", iid))
