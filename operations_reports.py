"""V2 reports routes."""

from fastapi import Depends
from .operations_common import (
    audit,
    booking_position,
    changed,
    event_body,
    fail,
    get,
    get_offer,
    idempotent,
    key,
    now,
    programme,
    record_event,
    same,
    scalar,
)
from .operations_models import Expense, Outreach, Reason


def register_routes(router, db, auth):
    @router.post("/programmes/{pid}/expenses", status_code=201)
    def expense(pid: str, b: Expense, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            old, d = idempotent(t, pid, b.event_key, "expense", event_body(b))
            if old:
                return old
            if b.commitment_id:
                c = same(get(t, "supplier_commitments", b.commitment_id), pid)
                if (
                    c["status"] != "confirmed"
                    or b.category != "seed_purchase"
                    or b.funding_id != c["funding_id"]
                ):
                    fail(409, "Expense must match confirmed purchase and funding")
                spent = scalar(
                    t,
                    "SELECT COALESCE(SUM(amount_paise),0) AS n FROM expenses WHERE commitment_id=?",
                    (c["id"],),
                )
                if spent + b.amount_paise > c["qty"] * c["unit_cost_paise"]:
                    fail(409, "Purchase expense exceeds committed cost")
            elif b.category == "seed_purchase":
                fail(422, "Purchase commitment required")
            if b.funding_id:
                f = same(get(t, "funding_allocations", b.funding_id), pid)
                if f["status"] != "approved":
                    fail(409, "Funding not approved")
                spent = scalar(
                    t,
                    "SELECT COALESCE(SUM(amount_paise),0) AS n FROM expenses WHERE funding_id=?",
                    (f["id"],),
                )
                obligations = scalar(
                    t,
                    "SELECT COALESCE(SUM(qty*unit_cost_paise),0) AS n FROM supplier_commitments WHERE funding_id=? AND status='confirmed'",
                    (f["id"],),
                )
                extra = scalar(
                    t,
                    "SELECT COALESCE(SUM(amount_paise),0) AS n FROM expenses WHERE funding_id=? AND commitment_id IS NULL",
                    (f["id"],),
                )
                if spent + b.amount_paise > f["ceiling_paise"] or (
                    not b.commitment_id
                    and obligations + extra + b.amount_paise > f["ceiling_paise"]
                ):
                    fail(409, "Funding budget exceeded")
            eid = key()
            t.execute(
                "INSERT INTO expenses(id,programme_id,commitment_id,funding_id,category,amount_paise,reference,created_by,created_at,event_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    eid,
                    pid,
                    b.commitment_id,
                    b.funding_id,
                    b.category,
                    b.amount_paise,
                    b.reference,
                    actor["id"],
                    now(),
                    b.event_key,
                ),
            )
            changed(t, pid)
            audit(t, p, actor, "expense_recorded", eid)
            return record_event(
                t, pid, b.event_key, "expense", d, get(t, "expenses", eid)
            )

    @router.get("/programmes/{pid}/expenses")
    def expenses(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor",))
            return t.all("SELECT * FROM expenses WHERE programme_id=?", (pid,))

    @router.post("/programmes/{pid}/offers/{oid}/outreach", status_code=201)
    def outreach(pid: str, oid: str, b: Outreach, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "intake"), write=True)
            get_offer(t, pid, oid)
            rid = key()
            t.execute(
                "INSERT INTO outreach_checks(id,programme_id,offer_id,area,barrier,evidence,action,status,created_by,created_at) VALUES(?,?,?,?,?,?,?,'open',?,?)",
                (
                    rid,
                    pid,
                    oid,
                    b.area,
                    b.barrier,
                    b.evidence,
                    b.action,
                    actor["id"],
                    now(),
                ),
            )
            audit(t, p, actor, "outreach_recorded", rid)
            return get(t, "outreach_checks", rid)

    @router.get("/programmes/{pid}/outreach")
    def outreach_list(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "intake"))
            return t.all("SELECT * FROM outreach_checks WHERE programme_id=?", (pid,))

    @router.post("/programmes/{pid}/outreach/{rid}/resolve")
    def outreach_resolve(pid: str, rid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "intake"), write=True)
            same(get(t, "outreach_checks", rid), pid)
            t.execute("UPDATE outreach_checks SET status='resolved' WHERE id=?", (rid,))
            audit(t, p, actor, "outreach_resolved", rid, {"reason": b.reason})
            return get(t, "outreach_checks", rid)

    @router.get("/programmes/{pid}/report")
    def report(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "reporter"))
            bookings = t.all(
                "SELECT * FROM operator_bookings WHERE programme_id=?", (pid,)
            )
            if actor["role"] == "sponsor" and len(bookings) < 5:
                return {
                    "suppressed": True,
                    "reason": "Small cohort; participant outcomes withheld",
                }
            eligible = [b for b in bookings if b["review_status"] == "eligible"]
            totals = {
                "bookings": len(bookings),
                "pending": sum(b["review_status"] == "pending" for b in bookings),
                "eligible_demand": sum(b["packs"] for b in eligible),
                "cancelled_bookings": sum(b["cancelled"] for b in bookings),
                "reserved_outstanding": 0,
                "issued": 0,
                "protected_demand": 0,
                "protected_issued": 0,
                "unresolved_active": 0,
            }
            for b in eligible:
                pos = booking_position(t, b)
                totals["reserved_outstanding"] += pos["outstanding"]
                totals["issued"] += pos["issued"]
                if not b["cancelled"]:
                    totals["unresolved_active"] += b["packs"] - pos["issued"]
                if b["source"] == "existing":
                    totals["protected_demand"] += b["packs"]
                    totals["protected_issued"] += pos["issued"]
            totals["timely_issued"] = scalar(
                t,
                "SELECT COALESCE(SUM(qty),0) AS n FROM pickup_issues WHERE programme_id=? AND timely=1",
                (pid,),
            )
            totals["returned"] = scalar(
                t,
                "SELECT COALESCE(SUM(qty),0) AS n FROM pickup_returns WHERE programme_id=?",
                (pid,),
            )
            totals["net_collected"] = totals["issued"] - totals["returned"]
            totals["actual_expense_paise"] = scalar(
                t,
                "SELECT COALESCE(SUM(amount_paise),0) AS n FROM expenses WHERE programme_id=?",
                (pid,),
            )
            return totals

    @router.get("/programmes/{pid}/audit")
    def operational_audit(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            p = programme(t, pid, actor, ("supervisor",))
            # Audit only resources belonging to the programme; avoid other staff/private account events in org.
            resource_queries = ["SELECT id FROM programmes WHERE id=?"] + [
                f"SELECT id FROM {table} WHERE programme_id=?"
                for table in (
                    "pickup_sites",
                    "programme_memberships",
                    "pickup_slots",
                    "offer_versions",
                    "operator_bookings",
                    "funding_allocations",
                    "supplier_commitments",
                    "stock_lots",
                    "plan_snapshots",
                    "decision_records",
                    "lot_reservations",
                    "pickup_issues",
                    "pickup_returns",
                    "reconciliation_records",
                    "expenses",
                    "outreach_checks",
                )
            ]
            sql = (
                "SELECT id,actor_id,event,resource_id,details,created_at FROM audit WHERE org_id=? AND event LIKE ? AND resource_id IN ("
                + " UNION ".join(resource_queries)
                + ") ORDER BY created_at DESC,id LIMIT 500"
            )
            return t.all(
                sql, (p["org_id"], "v2.%") + tuple(pid for _ in resource_queries)
            )
