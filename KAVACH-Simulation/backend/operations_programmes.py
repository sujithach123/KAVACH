"""V2 programmes routes."""

from fastapi import Depends
from .operations_common import (
    audit,
    changed,
    fail,
    get,
    get_offer,
    key,
    now,
    programme,
    same,
    scalar,
    staff,
    today,
)
from .operations_models import Membership, OfferTerms, Programme, Reason, Site


def register_routes(router, db, auth):
    @router.post("/organizations/{org_id}/programmes", status_code=201)
    def create_programme(org_id: str, b: Programme, actor=Depends(auth)):
        staff(actor)
        if actor["role"] != "admin" and actor["org_id"] != org_id:
            fail(404, "Organization not found")
        pid = key()
        with db.tx(True) as t:
            get(t, "organizations", org_id)
            t.execute(
                "INSERT INTO programmes(id,org_id,name,season,geography,owner_id,status,created_at) VALUES(?,?,?,?,?,?,'active',?)",
                (pid, org_id, b.name, b.season, b.geography, actor["id"], now()),
            )
            if actor["role"] != "admin":
                t.execute(
                    "INSERT INTO programme_memberships(id,programme_id,user_id,role) VALUES(?,?,?,'supervisor')",
                    (key(), pid, actor["id"]),
                )
            p = get(t, "programmes", pid)
            audit(t, p, actor, "programme_created", pid)
            return p

    @router.get("/programmes")
    def list_programmes(actor=Depends(auth)):
        with db.tx() as t:
            if actor["role"] == "admin":
                return t.all(
                    "SELECT * FROM programmes ORDER BY created_at DESC LIMIT 200"
                )
            if actor["role"] == "farmer":
                return t.all(
                    "SELECT DISTINCT p.id,p.name,p.season,p.geography FROM programmes p JOIN offer_versions o ON o.programme_id=p.id WHERE p.status='active' AND o.state='published' AND o.booking_cutoff>=? LIMIT 200",
                    (today(),),
                )
            rows = t.all(
                "SELECT DISTINCT p.* FROM programmes p JOIN programme_memberships m ON m.programme_id=p.id WHERE m.user_id=? AND m.active=1 AND p.org_id=? ORDER BY p.created_at DESC LIMIT 200",
                (actor["id"], actor["org_id"]),
            )
            return [
                {
                    **p,
                    "my_roles": sorted(
                        {
                            m["role"]
                            for m in t.all(
                                "SELECT role FROM programme_memberships WHERE programme_id=? AND user_id=? AND active=1",
                                (p["id"], actor["id"]),
                            )
                        }
                    ),
                    "my_pickup_sites": [
                        m["site_id"]
                        for m in t.all(
                            "SELECT site_id FROM programme_memberships WHERE programme_id=? AND user_id=? AND role='pickup' AND active=1",
                            (p["id"], actor["id"]),
                        )
                    ],
                }
                for p in rows
            ]

    @router.get("/programmes/{pid}/staff")
    def list_staff(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            p = programme(t, pid, actor, ("supervisor",))
            return t.all(
                "SELECT id,role,active FROM users WHERE org_id=? AND role IN ('operator','sponsor') ORDER BY id",
                (p["org_id"],),
            )

    @router.get("/programmes/{pid}/memberships")
    def memberships(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(t, pid, actor, ("supervisor",))
            return t.all(
                "SELECT * FROM programme_memberships WHERE programme_id=?", (pid,)
            )

    @router.post("/programmes/{pid}/memberships", status_code=201)
    def grant(pid: str, b: Membership, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            u = get(t, "users", b.user_id)
            if (
                u["org_id"] != p["org_id"]
                or u["role"] not in ("operator", "sponsor")
                or not u["active"]
            ):
                fail(404, "Staff not available")
            if u["role"] == "sponsor" and b.role != "reporter":
                fail(403, "Sponsor only allowed aggregate reporting")
            if b.role == "pickup":
                if not b.site_id:
                    fail(422, "Pickup role requires specific site")
                same(get(t, "pickup_sites", b.site_id), pid)
            elif b.site_id:
                fail(422, "Site scope only applies to pickup role")
            exists = t.one(
                "SELECT id FROM programme_memberships WHERE programme_id=? AND user_id=? AND role=? AND COALESCE(site_id,'')=? AND active=1",
                (pid, b.user_id, b.role, b.site_id or ""),
            )
            if exists:
                fail(409, "Membership already active")
            mid = key()
            t.execute(
                "INSERT INTO programme_memberships(id,programme_id,user_id,role,site_id) VALUES(?,?,?,?,?)",
                (mid, pid, b.user_id, b.role, b.site_id),
            )
            audit(t, p, actor, "member_granted", mid, {"role": b.role})
            return get(t, "programme_memberships", mid)

    @router.delete("/programmes/{pid}/memberships/{mid}")
    def revoke(pid: str, mid: str, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            m = same(get(t, "programme_memberships", mid), pid)
            if m["user_id"] == p["owner_id"] and m["role"] == "supervisor":
                fail(409, "Owner supervisor grant is protected")
            t.execute("UPDATE programme_memberships SET active=0 WHERE id=?", (mid,))
            audit(t, p, actor, "member_revoked", mid)
            return {"id": mid, "active": False}

    @router.post("/programmes/{pid}/sites", status_code=201)
    def site_create(pid: str, b: Site, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            sid = key()
            t.execute(
                "INSERT INTO pickup_sites(id,programme_id,name,location) VALUES(?,?,?,?)",
                (sid, pid, b.name, b.location),
            )
            changed(t, pid)
            audit(t, p, actor, "site_created", sid)
            return get(t, "pickup_sites", sid)

    @router.get("/programmes/{pid}/sites")
    def sites(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            programme(
                t,
                pid,
                actor,
                ("supervisor", "inventory", "intake", "reviewer", "pickup"),
            )
            rows = t.all("SELECT * FROM pickup_sites WHERE programme_id=?", (pid,))
            if actor["role"] != "admin":
                m = t.all(
                    "SELECT role,site_id FROM programme_memberships WHERE programme_id=? AND user_id=? AND active=1",
                    (pid, actor["id"]),
                )
                if not any(
                    x["role"] in ("supervisor", "inventory", "intake", "reviewer")
                    for x in m
                ):
                    rows = [r for r in rows if r["id"] in {x["site_id"] for x in m}]
            return rows

    @router.post("/programmes/{pid}/offers", status_code=201)
    def offer_create(pid: str, b: OfferTerms, actor=Depends(auth)):
        if (
            b.booking_cutoff.isoformat() < today()
            or b.booking_cutoff > b.delivery_cutoff
        ):
            fail(422, "Invalid cutoffs")
        if len(set(b.site_ids)) != len(b.site_ids):
            fail(422, "Duplicate site")
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            for sid in b.site_ids:
                same(get(t, "pickup_sites", sid), pid)
            family = b.family_id or key()
            version = 1
            if b.family_id:
                prior = t.one(
                    "SELECT * FROM offer_versions WHERE programme_id=? AND family_id=? ORDER BY version DESC LIMIT 1",
                    (pid, family),
                )
                if not prior:
                    fail(404, "Offer family not found")
                version = prior["version"] + 1
            oid = key()
            t.execute(
                "INSERT INTO offer_versions(id,programme_id,family_id,version,crop,variety,pack_kg,price_paise,eligibility,proof,channels,shortage_terms,booking_cutoff,delivery_cutoff,state,author_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'draft',?,?)",
                (
                    oid,
                    pid,
                    family,
                    version,
                    b.crop,
                    b.variety,
                    b.pack_kg,
                    b.price_paise,
                    b.eligibility,
                    b.proof,
                    b.channels,
                    b.shortage_terms,
                    b.booking_cutoff.isoformat(),
                    b.delivery_cutoff.isoformat(),
                    actor["id"],
                    now(),
                ),
            )
            for sid in b.site_ids:
                t.execute(
                    "INSERT INTO offer_sites(offer_id,site_id) VALUES(?,?)", (oid, sid)
                )
            changed(t, pid)
            audit(t, p, actor, "offer_version_created", oid, {"version": version})
            return get_offer(t, pid, oid)

    @router.post("/programmes/{pid}/offers/{oid}/publish")
    def publish(pid: str, oid: str, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            o = get_offer(t, pid, oid)
            if o["state"] != "draft" or o["booking_cutoff"] < today():
                fail(409, "Only current draft can be published")
            newest = scalar(
                t,
                "SELECT MAX(version) AS n FROM offer_versions WHERE family_id=?",
                (o["family_id"],),
            )
            if newest != o["version"]:
                fail(409, "Publish latest version only")
            t.execute(
                "UPDATE offer_versions SET state='closed' WHERE family_id=? AND state='published'",
                (o["family_id"],),
            )
            t.execute("UPDATE offer_versions SET state='published' WHERE id=?", (oid,))
            changed(t, pid)
            audit(t, p, actor, "offer_published", oid)
            return get_offer(t, pid, oid)

    @router.post("/programmes/{pid}/offers/{oid}/close")
    def close_offer(pid: str, oid: str, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            o = get_offer(t, pid, oid)
            t.execute("UPDATE offer_versions SET state='closed' WHERE id=?", (oid,))
            changed(t, pid)
            audit(t, p, actor, "offer_closed", oid)
            return {"state": "closed"}

    @router.get("/programmes/{pid}/offers")
    def offer_list(pid: str, actor=Depends(auth)):
        with db.tx() as t:
            if actor["role"] == "farmer":
                p = get(t, "programmes", pid)
                if p["status"] != "active":
                    return []
                rows = t.all(
                    "SELECT * FROM offer_versions WHERE programme_id=? AND state='published' AND booking_cutoff>=? ORDER BY created_at DESC",
                    (pid, today()),
                )
            else:
                programme(
                    t, pid, actor, ("supervisor", "reviewer", "intake", "inventory")
                )
                rows = t.all(
                    "SELECT * FROM offer_versions WHERE programme_id=? ORDER BY created_at DESC",
                    (pid,),
                )
            return [
                {
                    **{k: v for k, v in r.items() if k != "author_id"},
                    "sites": t.all(
                        "SELECT s.id,s.name,s.location FROM offer_sites a JOIN pickup_sites s ON s.id=a.site_id WHERE a.offer_id=?",
                        (r["id"],),
                    ),
                }
                for r in rows
            ]

    @router.post("/programmes/{pid}/close")
    def close_programme(pid: str, b: Reason, actor=Depends(auth)):
        with db.tx(True) as t:
            p = programme(t, pid, actor, ("supervisor",), write=True)
            if t.one(
                "SELECT id FROM lot_reservations WHERE programme_id=? AND qty>issued+released",
                (pid,),
            ) or t.one(
                "SELECT id FROM reconciliation_records WHERE programme_id=? AND status='open'",
                (pid,),
            ):
                fail(409, "Outstanding reservations or reconciliation must be resolved")
            if t.one(
                "SELECT id FROM offer_versions WHERE programme_id=? AND state='published'",
                (pid,),
            ):
                fail(409, "Close published offers first")
            t.execute("UPDATE programmes SET status='closed' WHERE id=?", (pid,))
            changed(t, pid)
            audit(t, p, actor, "programme_closed", pid, {"reason": b.reason})
            return {"id": pid, "status": "closed"}
