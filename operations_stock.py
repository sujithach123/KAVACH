"""V2 stock routes."""

from fastapi import Depends
from .operations_common import (
    allowed_site,
    audit,
    changed,
    event_body,
    fail,
    get,
    get_offer,
    idempotent,
    key,
    lot_offer,
    lot_position,
    movement,
    now,
    programme,
    record_event,
    same,
    scalar,
    today,
)
from .operations_models import (
    Commitment,
    Count,
    Damage,
    Delay,
    Funding,
    Move,
    Reason,
    Receipt,
)


def register_routes(router, db, auth):
    @router.post("/programmes/{pid}/offers/{oid}/funding", status_code=201)
    def funding(pid: str, oid: str, b: Funding, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            get_offer(t, pid, oid)
            fid = key()
            t.execute(
                "INSERT INTO funding_allocations(id,programme_id,offer_id,sponsor_ref,ceiling_packs,ceiling_paise,status,created_at) VALUES(?,?,?,?,?,?,'proposed',?)",
                (fid, pid, oid, b.sponsor_ref, b.ceiling_packs, b.ceiling_paise, now()),
            )
            changed(t, pid)
            audit(t, p, actor, "funding_proposed", fid)
            return get(t, "funding_allocations", fid)

    @router.post("/programmes/{pid}/funding/{fid}/approve")
    def funding_approve(pid: str, fid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            f = same(get(t, "funding_allocations", fid), pid)
            if f["status"] != "proposed":
                fail(409, "Funding must be proposed")
            t.execute(
                "UPDATE funding_allocations SET status='approved',approved_by=? WHERE id=?",
                (actor["id"], fid),
            )
            changed(t, pid)
            audit(t, p, actor, "funding_approved", fid, {"reason": b.reason})
            return get(t, "funding_allocations", fid)

    @router.get("/programmes/{pid}/funding")
    def funding_list(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory"))
            return t.all(
                "SELECT * FROM funding_allocations WHERE programme_id=?", (pid,)
            )

    @router.post("/programmes/{pid}/offers/{oid}/commitments", status_code=201)
    def commitment(pid: str, oid: str, b: Commitment, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            get_offer(t, pid, oid)
            if b.route == "sponsored":
                if not b.funding_id:
                    fail(422, "Sponsored funding allocation required")
                f = same(get(t, "funding_allocations", b.funding_id), pid)
                if f["offer_id"] != oid:
                    fail(409, "Funding is not allocated to this offer version")
            elif b.funding_id:
                fail(422, "Ordinary commitment must not draw from restricted funding")
            cid = key()
            t.execute(
                "INSERT INTO supplier_commitments(id,programme_id,offer_id,supplier_ref,route,funding_id,qty,unit_cost_paise,promised_date,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,'proposed',?)",
                (
                    cid,
                    pid,
                    oid,
                    b.supplier_ref,
                    b.route,
                    b.funding_id,
                    b.qty,
                    b.unit_cost_paise,
                    b.promised_date.isoformat(),
                    now(),
                ),
            )
            changed(t, pid)
            audit(t, p, actor, "supplier_proposed", cid)
            return get(t, "supplier_commitments", cid)

    @router.post("/programmes/{pid}/commitments/{cid}/confirm")
    def confirm_commitment(pid: str, cid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            c = same(get(t, "supplier_commitments", cid), pid)
            if c["status"] != "proposed":
                fail(409, "Commitment must be proposed")
            if c["funding_id"]:
                f = same(get(t, "funding_allocations", c["funding_id"]), pid)
                if f["status"] != "approved":
                    fail(409, "Funding not approved")
                units = scalar(
                    t,
                    "SELECT COALESCE(SUM(qty),0) AS n FROM supplier_commitments WHERE funding_id=? AND status='confirmed'",
                    (f["id"],),
                )
                costs = scalar(
                    t,
                    "SELECT COALESCE(SUM(qty*unit_cost_paise),0) AS n FROM supplier_commitments WHERE funding_id=? AND status='confirmed'",
                    (f["id"],),
                )
                additional = scalar(
                    t,
                    "SELECT COALESCE(SUM(amount_paise),0) AS n FROM expenses WHERE funding_id=? AND commitment_id IS NULL",
                    (f["id"],),
                )
                if (
                    units + c["qty"] > f["ceiling_packs"]
                    or costs + c["qty"] * c["unit_cost_paise"] + additional
                    > f["ceiling_paise"]
                ):
                    fail(409, "Funding quantity or budget ceiling exceeded")
            t.execute(
                "UPDATE supplier_commitments SET status='confirmed' WHERE id=?", (cid,)
            )
            changed(t, pid)
            audit(t, p, actor, "supplier_confirmed", cid, {"reason": b.reason})
            return get(t, "supplier_commitments", cid)

    @router.post("/programmes/{pid}/commitments/{cid}/delay")
    def delay(pid: str, cid: str, b: Delay, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            c = same(get(t, "supplier_commitments", cid), pid)
            if c["status"] != "confirmed":
                fail(409, "Only confirmed commitments can be rescheduled")
            t.execute(
                "UPDATE supplier_commitments SET promised_date=? WHERE id=?",
                (b.promised_date.isoformat(), cid),
            )
            changed(t, pid)
            audit(t, p, actor, "supplier_date_changed", cid, {"reason": b.reason})
            return get(t, "supplier_commitments", cid)

    @router.post("/programmes/{pid}/commitments/{cid}/cancel")
    def cancel_commitment(pid: str, cid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            c = same(get(t, "supplier_commitments", cid), pid)
            if t.one(
                "SELECT id FROM stock_lots WHERE commitment_id=?", (cid,)
            ) or t.one("SELECT id FROM expenses WHERE commitment_id=?", (cid,)):
                fail(409, "Received or paid commitments cannot be cancelled")
            t.execute(
                "UPDATE supplier_commitments SET status='cancelled' WHERE id=?", (cid,)
            )
            changed(t, pid)
            audit(t, p, actor, "supplier_cancelled", cid, {"reason": b.reason})
            return {"status": "cancelled"}

    @router.get("/programmes/{pid}/commitments")
    def commitments(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory"))
            return t.all(
                "SELECT * FROM supplier_commitments WHERE programme_id=?", (pid,)
            )

    @router.post("/programmes/{pid}/commitments/{cid}/receipts", status_code=201)
    def receipt(pid: str, cid: str, b: Receipt, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            c = same(get(t, "supplier_commitments", cid), pid)
            old, d = idempotent(
                t, pid, b.event_key, "receipt", event_body(b, commitment_id=cid)
            )
            if old:
                return old
            site = same(get(t, "pickup_sites", b.site_id), pid)
            allowed_site(t, c["offer_id"], site["id"])
            if (
                c["status"] != "confirmed"
                or not b.verified
                or not site["active"]
                or b.received_date.isoformat() > today()
            ):
                fail(
                    409,
                    "Receipt requires confirmed commitment, active site and verified physical stock",
                )
            received = scalar(
                t,
                "SELECT COALESCE(SUM(m.qty),0) AS n FROM stock_movements m JOIN stock_lots l ON l.id=m.lot_id WHERE l.commitment_id=? AND m.kind='receipt'",
                (cid,),
            )
            if received + b.qty > c["qty"]:
                fail(409, "Receipt exceeds commitment")
            lid = key()
            t.execute(
                "INSERT INTO stock_lots(id,programme_id,commitment_id,site_id,lot_ref,released,received_date,created_at) VALUES(?,?,?,?,?,1,?,?)",
                (
                    lid,
                    pid,
                    cid,
                    b.site_id,
                    b.lot_ref,
                    b.received_date.isoformat(),
                    now(),
                ),
            )
            movement(t, pid, lid, "receipt", b.qty, cid, "Verified delivery", actor)
            changed(t, pid)
            audit(t, p, actor, "stock_received", lid, {"qty": b.qty})
            return record_event(
                t, pid, b.event_key, "receipt", d, {"id": lid, "qty": b.qty}
            )

    @router.get("/programmes/{pid}/stock")
    def stock(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory"))
            return [
                {**r, **lot_position(t, r)}
                for r in t.all("SELECT * FROM stock_lots WHERE programme_id=?", (pid,))
            ]

    @router.get("/programmes/{pid}/stock/{lid}/movements")
    def ledger(pid: str, lid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory"))
            same(get(t, "stock_lots", lid), pid)
            return t.all(
                "SELECT * FROM stock_movements WHERE lot_id=? ORDER BY created_at,id",
                (lid,),
            )

    @router.post("/programmes/{pid}/stock/{lid}/transfer")
    def transfer(pid: str, lid: str, b: Move, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            l = same(get(t, "stock_lots", lid), pid)
            s = same(get(t, "pickup_sites", b.site_id), pid)
            old, d = idempotent(
                t, pid, b.event_key, "transfer", event_body(b, lot_id=lid)
            )
            if old:
                return old
            allowed_site(t, lot_offer(t, l)["offer_id"], s["id"])
            if (
                l["site_id"] == s["id"]
                or not s["active"]
                or lot_position(t, l)["free"] < b.qty
            ):
                fail(409, "Transfer exceeds free stock or destination invalid")
            new = key()
            t.execute(
                "INSERT INTO stock_lots(id,programme_id,commitment_id,site_id,lot_ref,parent_lot_id,released,received_date,created_at) VALUES(?,?,?,?,?,?,1,?,?)",
                (
                    new,
                    pid,
                    l["commitment_id"],
                    s["id"],
                    l["lot_ref"],
                    lid,
                    l["received_date"],
                    now(),
                ),
            )
            movement(t, pid, lid, "transfer_out", -b.qty, new, b.reason, actor)
            movement(t, pid, new, "transfer_in", b.qty, lid, b.reason, actor)
            changed(t, pid)
            audit(t, p, actor, "stock_transferred", new, {"qty": b.qty})
            return record_event(
                t, pid, b.event_key, "transfer", d, {"id": new, "qty": b.qty}
            )

    @router.post("/programmes/{pid}/stock/{lid}/damage")
    def damage(pid: str, lid: str, b: Damage, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            l = same(get(t, "stock_lots", lid), pid)
            old, d = idempotent(
                t, pid, b.event_key, "damage", event_body(b, lot_id=lid)
            )
            if old:
                return old
            if lot_position(t, l)["free"] < b.qty:
                fail(409, "Damage exceeds unreserved stock; reconcile first")
            movement(t, pid, lid, "damage", -b.qty, b.event_key, b.reason, actor)
            changed(t, pid)
            audit(t, p, actor, "damage_recorded", lid, {"qty": b.qty})
            return record_event(
                t, pid, b.event_key, "damage", d, {"id": lid, "qty": b.qty}
            )

    @router.post("/programmes/{pid}/stock/{lid}/counts", status_code=201)
    def count(pid: str, lid: str, b: Count, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor", "inventory"), write=True)
            l = same(get(t, "stock_lots", lid), pid)
            pos = lot_position(t, l)
            if pos["reconciliation_hold"]:
                fail(409, "Resolve existing open discrepancy first")
            n = b.counted - pos["on_hand"]
            rid = key()
            t.execute(
                "INSERT INTO reconciliation_records(id,programme_id,lot_id,expected,counted,discrepancy,status,note,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    rid,
                    pid,
                    lid,
                    pos["on_hand"],
                    b.counted,
                    n,
                    "open" if n else "matched",
                    b.note,
                    actor["id"],
                    now(),
                ),
            )
            changed(t, pid)
            audit(t, p, actor, "physical_count", rid, {"discrepancy": n})
            return get(t, "reconciliation_records", rid)

    @router.post("/programmes/{pid}/reconciliations/{rid}/resolve")
    def reconcile(pid: str, rid: str, b: Count, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            r = same(get(t, "reconciliation_records", rid), pid)
            l = get(t, "stock_lots", r["lot_id"])
            pos = lot_position(t, l)
            if (
                r["status"] != "open"
                or b.counted > pos["on_hand"]
                or b.counted < pos["outstanding"]
            ):
                fail(
                    409,
                    "Resolution cannot create stock or harm outstanding reservations; verify recount or release affected reservations",
                )
            if b.counted < pos["on_hand"]:
                movement(
                    t,
                    pid,
                    l["id"],
                    "reconciliation_loss",
                    b.counted - pos["on_hand"],
                    rid,
                    b.note,
                    actor,
                )
            t.execute(
                "UPDATE reconciliation_records SET status='resolved',resolved_by=?,resolution=? WHERE id=?",
                (actor["id"], b.note, rid),
            )
            changed(t, pid)
            audit(t, p, actor, "reconciled", rid, {"verified_count": b.counted})
            return get(t, "reconciliation_records", rid)

    @router.get("/programmes/{pid}/reconciliations")
    def reconciliations(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor", "inventory"))
            return t.all(
                "SELECT * FROM reconciliation_records WHERE programme_id=?", (pid,)
            )
