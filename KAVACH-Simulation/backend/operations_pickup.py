"""V2 pickup routes."""

from fastapi import Depends
from .operations_common import (
    audit,
    changed,
    event_body,
    fail,
    get,
    handover,
    idempotent,
    key,
    lot_position,
    movement,
    now,
    programme,
    record_event,
    same,
    scalar,
    slot_free,
    today,
    update,
)
from .operations_models import Handover, OfflineBatch, Reason, Return, Slot


def register_routes(router, db, auth):
    @router.post("/programmes/{pid}/slots", status_code=201)
    def slot_create(pid: str, b: Slot, actor=Depends(auth)):
        if (
            b.day.isoformat() < today()
            or b.start_time >= b.end_time
            or b.start_time.tzinfo
            or b.end_time.tzinfo
        ):
            fail(422, "Use a future/current day and local start/end times")
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            s = same(get(t, "pickup_sites", b.site_id), pid)
            if not s["active"]:
                fail(409, "Site is inactive")
            start = b.start_time.isoformat()
            end = b.end_time.isoformat()
            if t.one(
                "SELECT id FROM pickup_slots WHERE site_id=? AND day=? AND status='open' AND start_time<? AND end_time>?",
                (s["id"], b.day.isoformat(), end, start),
            ):
                fail(409, "Pickup slots overlap at this site")
            sid = key()
            t.execute(
                "INSERT INTO pickup_slots(id,programme_id,site_id,day,start_time,end_time,capacity,status) VALUES(?,?,?,?,?,?,?,'open')",
                (sid, pid, s["id"], b.day.isoformat(), start, end, b.capacity),
            )
            changed(t, pid)
            audit(t, p, actor, "slot_created", sid)
            return get(t, "pickup_slots", sid)

    @router.get("/programmes/{pid}/slots")
    def slots(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory", "intake", "pickup"))
            rows = t.all(
                "SELECT * FROM pickup_slots WHERE programme_id=? ORDER BY day,start_time",
                (pid,),
            )
            if actor["role"] != "admin":
                m = t.all(
                    "SELECT role,site_id FROM programme_memberships WHERE programme_id=? AND user_id=? AND active=1",
                    (pid, actor["id"]),
                )
                if not any(
                    x["role"] in ("supervisor", "inventory", "intake") for x in m
                ):
                    rows = [
                        r for r in rows if r["site_id"] in {x["site_id"] for x in m}
                    ]
            return [{**s, "capacity_remaining": slot_free(t, s)} for s in rows]

    @router.post("/programmes/{pid}/issues", status_code=201)
    def issue(pid: str, b: Handover, actor=Depends(auth)):
        with db.tx(True) as t:
            t.lock("programme:" + pid)
            return handover(t, pid, b, actor, False)

    @router.post("/programmes/{pid}/offline-sync")
    def sync(pid: str, b: OfflineBatch, actor=Depends(auth)):
        with db.tx(True) as t:
            t.lock("programme:" + pid)
            for event in sorted({e.event_key for e in b.events}):
                t.lock("event:" + event)
            return {"issues": [handover(t, pid, e, actor, True) for e in b.events]}

    @router.get("/programmes/{pid}/sites/{sid}/register")
    def register(pid: str, sid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "pickup"), sid)
            same(get(t, "pickup_sites", sid), pid)
            return t.all(
                "SELECT r.id AS reservation_id,r.booking_id,r.qty,r.issued,r.released,r.expires_day,s.day,s.start_time,s.end_time FROM lot_reservations r JOIN pickup_slots s ON s.id=r.slot_id WHERE r.programme_id=? AND s.site_id=? AND r.qty>r.issued+r.released ORDER BY s.day,s.start_time",
                (pid, sid),
            )

    @router.get("/programmes/{pid}/issues")
    def issue_history(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor",))
            return t.all(
                "SELECT i.*,r.booking_id,COALESCE((SELECT SUM(pr.qty) FROM pickup_returns pr WHERE pr.issue_id=i.id),0) AS returned FROM pickup_issues i JOIN lot_reservations r ON r.id=i.reservation_id WHERE i.programme_id=? ORDER BY i.recorded_at DESC LIMIT 500",
                (pid,),
            )

    @router.post("/programmes/{pid}/issues/{iid}/returns")
    def returns(pid: str, iid: str, b: Return, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            i = same(get(t, "pickup_issues", iid), pid)
            r = get(t, "lot_reservations", i["reservation_id"])
            l = get(t, "stock_lots", r["lot_id"])
            old, d = idempotent(
                t, pid, b.event_key, "return", event_body(b, issue_id=iid)
            )
            if old:
                return old
            n = scalar(
                t,
                "SELECT COALESCE(SUM(qty),0) AS n FROM pickup_returns WHERE issue_id=?",
                (iid,),
            )
            if n + b.qty > i["qty"] or lot_position(t, l)["reconciliation_hold"]:
                fail(409, "Return exceeds issue or lot under reconciliation")
            rid = key()
            t.execute(
                "INSERT INTO pickup_returns(id,programme_id,issue_id,qty,reusable,reason,actor_id,created_at,event_key) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    rid,
                    pid,
                    iid,
                    b.qty,
                    int(b.reusable),
                    b.reason,
                    actor["id"],
                    now(),
                    b.event_key,
                ),
            )
            movement(t, pid, l["id"], "return", b.qty, rid, b.reason, actor)
            if not b.reusable:
                movement(t, pid, l["id"], "damage", -b.qty, rid, b.reason, actor)
            changed(t, pid)
            audit(t, p, actor, "pickup_returned", rid, {"qty": b.qty})
            update(t, r["booking_id"], "returned", "Return recorded.")
            return record_event(
                t, pid, b.event_key, "return", d, get(t, "pickup_returns", rid)
            )

    @router.post("/programmes/{pid}/slots/{sid}/close")
    def close_slot(pid: str, sid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            same(get(t, "pickup_slots", sid), pid)
            outstanding = scalar(
                t,
                "SELECT COALESCE(SUM(qty-issued-released),0) AS n FROM lot_reservations WHERE slot_id=?",
                (sid,),
            )
            if outstanding:
                fail(
                    409,
                    "Release or fulfil outstanding reservations before closing slot",
                )
            t.execute("UPDATE pickup_slots SET status='closed' WHERE id=?", (sid,))
            changed(t, pid)
            audit(t, p, actor, "slot_closed", sid, {"reason": b.reason})
            return {"id": sid, "status": "closed"}
