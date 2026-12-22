"""V2 bookings routes."""

from fastapi import Depends
from .operations_common import (
    allowed_site,
    audit,
    booking_position,
    booking_view,
    calculate,
    changed,
    event_body,
    fail,
    get,
    get_offer,
    idempotent,
    j,
    json,
    key,
    lot_offer,
    lot_position,
    now,
    programme,
    protected_demand,
    record_event,
    release_qty,
    same,
    site_capacity,
    slot_free,
    stock_for_offer,
    today,
    update,
)
from .operations_models import (
    Allocation,
    Approval,
    Booking,
    Eligibility,
    Reason,
    Release,
)


def register_routes(router, db, auth):
    @router.post("/programmes/{pid}/offers/{oid}/bookings", status_code=201)
    def book(pid: str, oid: str, b: Booking, actor=Depends(auth)):
        with db.tx(True) as t:
            t.lock("programme:" + pid)
            p = get(t, "programmes", pid)
            o = get_offer(t, pid, oid)
            if p["status"] != "active":
                fail(409, "Programme closed")
            if actor["role"] == "farmer":
                if b.participant_ref or b.existing_commitment:
                    fail(403, "Staff-only fields")
                participant = "account:" + actor["id"]
                usr = actor["id"]
                source = "farmer"
            else:
                programme(t, pid, actor, ("supervisor", "intake"), write=True)
                if not b.participant_ref:
                    fail(422, "Opaque partner participant reference required")
                if b.existing_commitment:
                    programme(t, pid, actor, ("supervisor",), write=True)
                if b.existing_commitment and b.barrier == "Affordability":
                    fail(
                        422,
                        "Existing protected commitments use ordinary supply; sponsored protected imports need explicit separate workflow",
                    )
                participant = "partner:" + b.participant_ref
                usr = None
                source = "existing" if b.existing_commitment else "assisted"
            if source != "existing" and (
                o["state"] != "published" or o["booking_cutoff"] < today()
            ):
                fail(409, "Offer not open for booking")
            if source == "existing" and o["state"] == "draft":
                fail(409, "Existing commitments require published terms")
            allowed_site(t, oid, b.site_id)
            s = same(get(t, "pickup_sites", b.site_id), pid)
            if not s["active"]:
                fail(409, "Site inactive")
            if t.one(
                "SELECT id FROM operator_bookings WHERE offer_id=? AND participant_ref=?",
                (oid, participant),
            ):
                fail(409, "Booking already exists")
            id = key()
            status = "eligible" if source == "existing" else "pending"
            t.execute(
                "INSERT INTO operator_bookings(id,programme_id,offer_id,user_id,participant_ref,site_id,area,packs,barrier,language,contact_preference,source,review_status,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    id,
                    pid,
                    oid,
                    usr,
                    participant,
                    b.site_id,
                    b.area,
                    b.packs,
                    b.barrier,
                    b.language,
                    b.contact_preference,
                    source,
                    status,
                    actor["id"],
                    now(),
                ),
            )
            if source == "existing":
                t.execute(
                    "INSERT INTO eligibility_decisions(id,booking_id,offer_id,status,reason_code,reviewer_id,created_at) VALUES(?,?,?,'eligible','existing_verified_commitment',?,?)",
                    (key(), id, oid, actor["id"], now()),
                )
            changed(t, pid)
            update(
                t,
                id,
                "request",
                "Request recorded; no stock promised until reservation.",
            )
            audit(
                t, p, actor, "booking_created", id, {"source": source, "packs": b.packs}
            )
            return booking_view(t, get(t, "operator_bookings", id))

    @router.get("/bookings/mine")
    def mine(actor=Depends(auth)):
        if actor["role"] != "farmer":
            fail(403, "Farmer account required")
        with db.tx() as t:
            return [
                booking_view(t, b)
                for b in t.all(
                    "SELECT * FROM operator_bookings WHERE user_id=? ORDER BY created_at DESC LIMIT 200",
                    (actor["id"],),
                )
            ]

    @router.get("/programmes/{pid}/bookings")
    def bookings(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "reviewer", "intake"))
            return [
                booking_view(t, b, True)
                for b in t.all(
                    "SELECT * FROM operator_bookings WHERE programme_id=? ORDER BY created_at DESC LIMIT 500",
                    (pid,),
                )
            ]

    @router.get("/programmes/{pid}/bookings/{bid}/updates")
    def updates(pid: str, bid: str, actor=Depends(auth)):
        with db.tx() as t:
            b = same(get(t, "operator_bookings", bid), pid)
            if actor["role"] == "farmer":
                if b["user_id"] != actor["id"]:
                    fail(404, "Booking not found")
            else:
                programme(t, pid, actor, ("supervisor", "intake", "reviewer"))
            return t.all(
                "SELECT kind,message,created_at FROM booking_updates WHERE booking_id=? ORDER BY created_at,id",
                (bid,),
            )

    @router.post("/programmes/{pid}/bookings/{bid}/review")
    def review(pid: str, bid: str, b: Eligibility, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "reviewer"), write=True)
            r = same(get(t, "operator_bookings", bid), pid)
            pos = booking_position(t, r)
            if r["cancelled"] or pos["reserved"] or r["source"] == "existing":
                fail(409, "Review locked for protected, reserved or cancelled booking")
            if b.status == "eligible" and b.reason_code != "approved_policy":
                fail(422, "Eligibility requires approved programme policy")
            if b.status == "ineligible" and b.reason_code != "outside_policy":
                fail(422, "Incomplete evidence remains pending")
            if b.status == "pending" and b.reason_code not in (
                "insufficient_evidence",
                "clarification_required",
            ):
                fail(422, "Pending status requires clarification reason")
            t.execute(
                "INSERT INTO eligibility_decisions(id,booking_id,offer_id,status,reason_code,reviewer_id,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    key(),
                    bid,
                    r["offer_id"],
                    b.status,
                    b.reason_code,
                    actor["id"],
                    now(),
                ),
            )
            t.execute(
                "UPDATE operator_bookings SET review_status=? WHERE id=?",
                (b.status, bid),
            )
            changed(t, pid)
            update(t, bid, "eligibility", "Eligibility review: " + b.status)
            audit(t, p, actor, "eligibility_reviewed", bid, {"status": b.status})
            return booking_view(t, get(t, "operator_bookings", bid))

    @router.get("/programmes/{pid}/bookings/{bid}/eligibility")
    def eligibility_history(pid: str, bid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "reviewer"))
            same(get(t, "operator_bookings", bid), pid)
            return t.all(
                "SELECT * FROM eligibility_decisions WHERE booking_id=? ORDER BY created_at,id",
                (bid,),
            )

    @router.post("/programmes/{pid}/bookings/{bid}/reservations", status_code=201)
    def reserve(pid: str, bid: str, b: Allocation, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            bk = same(get(t, "operator_bookings", bid), pid)
            old, d = idempotent(
                t, pid, b.event_key, "reserve", event_body(b, booking_id=bid)
            )
            if old:
                return old
            l = same(get(t, "stock_lots", b.lot_id), pid)
            s = same(get(t, "pickup_slots", b.slot_id), pid)
            c = lot_offer(t, l)
            o = get_offer(t, pid, bk["offer_id"])
            if (
                not b.consent
                or bk["cancelled"]
                or bk["review_status"] != "eligible"
                or b.qty > booking_position(t, bk)["unreserved"]
            ):
                fail(409, "Consent, eligibility and available booking demand required")
            if (
                c["offer_id"] != o["id"]
                or l["site_id"] != bk["site_id"]
                or s["site_id"] != bk["site_id"]
                or not get(t, "pickup_sites", bk["site_id"])["active"]
                or s["status"] != "open"
                or not today() <= s["day"] <= o["delivery_cutoff"]
            ):
                fail(409, "Lot, booking and valid pickup slot must match")
            if lot_position(t, l)["free"] < b.qty or slot_free(t, s) < b.qty:
                fail(409, "Insufficient verified stock or slot capacity")
            if bk["source"] == "existing":
                if c["route"] != "ordinary" or b.decision_id:
                    fail(409, "Protected commitments require ordinary stock")
                changed(t, pid)
            else:
                if o["state"] == "draft" or not b.decision_id:
                    fail(409, "Published offer and approved plan required")
                dr = same(get(t, "decision_records", b.decision_id), pid)
                snap = get(t, "plan_snapshots", dr["snapshot_id"])
                if (
                    not dr["active"]
                    or snap["offer_id"] != o["id"]
                    or snap["revision"] != p["revision"]
                    or dr["ceiling"] - dr["used"] < b.qty
                ):
                    fail(409, "Decision is stale or ceiling exceeded")
                protected = protected_demand(t, o["id"], bk["site_id"])
                if (
                    site_capacity(t, o["id"], bk["site_id"], o["delivery_cutoff"])
                    - protected
                    < b.qty
                ):
                    fail(409, "Capacity protected for existing commitments")
                if bk["barrier"] == "Affordability":
                    if c["route"] != "sponsored" or dr["route"] != "combined":
                        fail(409, "Affordability requires approved sponsored route")
                elif (
                    c["route"] != "ordinary"
                    or stock_for_offer(t, o["id"], bk["site_id"])["ordinary"]
                    - protected
                    < b.qty
                ):
                    fail(409, "Ordinary stock protected for existing commitments")
                t.execute(
                    "UPDATE decision_records SET used=used+? WHERE id=?",
                    (b.qty, b.decision_id),
                )
            rid = key()
            t.execute(
                "INSERT INTO lot_reservations(id,programme_id,booking_id,lot_id,slot_id,decision_id,qty,expires_day,created_by,created_at,event_key) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rid,
                    pid,
                    bid,
                    b.lot_id,
                    b.slot_id,
                    b.decision_id,
                    b.qty,
                    s["day"],
                    actor["id"],
                    now(),
                    b.event_key,
                ),
            )
            update(t, bid, "reserved", "Pickup reservation created.")
            audit(t, p, actor, "reservation_created", rid, {"qty": b.qty})
            return record_event(
                t, pid, b.event_key, "reserve", d, get(t, "lot_reservations", rid)
            )

    @router.post("/programmes/{pid}/reservations/{rid}/release")
    def release(pid: str, rid: str, b: Release, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            r = same(get(t, "lot_reservations", rid), pid)
            old, d = idempotent(
                t, pid, b.event_key, "release", event_body(b, reservation_id=rid)
            )
            if old:
                return old
            release_qty(t, p, actor, r, b.qty, b.reason, b.event_key)
            changed(t, pid)
            return record_event(
                t, pid, b.event_key, "release", d, get(t, "lot_reservations", rid)
            )

    @router.post("/programmes/{pid}/bookings/{bid}/cancel")
    def cancel_booking(pid: str, bid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            bk = same(get(t, "operator_bookings", bid), pid)
            if bk["cancelled"]:
                return booking_view(t, bk)
            for r in t.all("SELECT * FROM lot_reservations WHERE booking_id=?", (bid,)):
                outstanding = r["qty"] - r["issued"] - r["released"]
                if outstanding:
                    release_qty(t, p, actor, r, outstanding, b.reason, key())
            t.execute("UPDATE operator_bookings SET cancelled=1 WHERE id=?", (bid,))
            changed(t, pid)
            update(t, bid, "cancelled", "Uncollected booking quantities cancelled.")
            audit(t, p, actor, "booking_cancelled", bid, {"reason": b.reason})
            return booking_view(t, get(t, "operator_bookings", bid))

    @router.post("/programmes/{pid}/reservations/expire")
    def expire_reservations(pid: str, b: Reason, actor=Depends(auth)):
        # Explicit staff operation, never automatically discards a paper register.
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            expired = t.all(
                "SELECT * FROM lot_reservations WHERE programme_id=? AND expires_day<? AND qty>issued+released",
                (pid, today()),
            )
            for r in expired:
                release_qty(
                    t,
                    p,
                    actor,
                    r,
                    r["qty"] - r["issued"] - r["released"],
                    b.reason,
                    key(),
                )
            if expired:
                changed(t, pid)
            return {"expired_reservations": len(expired)}

    @router.post("/programmes/{pid}/offers/{oid}/snapshots", status_code=201)
    def snapshot(pid: str, oid: str, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            o = get_offer(t, pid, oid)
            facts = calculate(t, p, o)
            sid = key()
            t.execute(
                "INSERT INTO plan_snapshots(id,programme_id,offer_id,revision,facts,created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                (sid, pid, oid, p["revision"], j(facts), actor["id"], now()),
            )
            audit(t, p, actor, "plan_frozen", sid)
            return {"id": sid, **facts}

    @router.get("/programmes/{pid}/offers/{oid}/plan")
    def live_plan(pid: str, oid: str, actor=Depends(auth)):
        with db.tx() as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"))
            return calculate(t, p, get_offer(t, pid, oid))

    @router.post("/programmes/{pid}/snapshots/{sid}/approve", status_code=201)
    def approve(pid: str, sid: str, b: Approval, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            s = same(get(t, "plan_snapshots", sid), pid)
            if s["revision"] != p["revision"]:
                fail(409, "Stale snapshot: create a new plan")
            if get_offer(t, pid, s["offer_id"])["state"] == "draft":
                fail(409, "Offer must have published terms")
            ceiling = min(
                json.loads(s["facts"])[b.route + "_feasible"],
                calculate(t, p, get_offer(t, pid, s["offer_id"]))[
                    b.route + "_feasible"
                ],
            )
            if ceiling <= 0:
                fail(409, "No feasible allocation")
            t.execute(
                "UPDATE decision_records SET active=0 WHERE programme_id=? AND active=1",
                (pid,),
            )
            did = key()
            t.execute(
                "INSERT INTO decision_records(id,programme_id,snapshot_id,route,ceiling,approved_by,reason,active,created_at) VALUES(?,?,?,?,?,?,?,1,?)",
                (did, pid, sid, b.route, ceiling, actor["id"], b.reason, now()),
            )
            audit(t, p, actor, "plan_approved", did, {"ceiling": ceiling})
            return get(t, "decision_records", did)

    @router.get("/programmes/{pid}/decisions")
    def decisions(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor",))
            return t.all(
                "SELECT d.*,s.offer_id,s.revision,s.facts FROM decision_records d JOIN plan_snapshots s ON s.id=d.snapshot_id WHERE d.programme_id=?",
                (pid,),
            )
