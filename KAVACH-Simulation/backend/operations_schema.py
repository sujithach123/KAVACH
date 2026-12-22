"""Version 2 operational ledger. V1 demo tables remain intact."""

SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS programmes (
 id TEXT PRIMARY KEY, org_id TEXT NOT NULL REFERENCES organizations(id), name TEXT NOT NULL, season TEXT NOT NULL,
 geography TEXT NOT NULL, owner_id TEXT NOT NULL REFERENCES users(id), status TEXT NOT NULL CHECK(status IN ('active','closed')),
 revision BIGINT NOT NULL DEFAULT 1, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS pickup_sites (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), name TEXT NOT NULL, location TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS programme_memberships (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), user_id TEXT NOT NULL REFERENCES users(id),
 role TEXT NOT NULL CHECK(role IN ('supervisor','reviewer','intake','inventory','pickup','reporter')),
 site_id TEXT REFERENCES pickup_sites(id), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 CHECK((role='pickup' AND site_id IS NOT NULL) OR (role<>'pickup' AND site_id IS NULL))
);
CREATE INDEX IF NOT EXISTS programme_membership_lookup ON programme_memberships(programme_id,user_id,active);
CREATE TABLE IF NOT EXISTS pickup_slots (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), site_id TEXT NOT NULL REFERENCES pickup_sites(id),
 day TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity>0), status TEXT NOT NULL CHECK(status IN ('open','closed')),
 CHECK(start_time<end_time)
);
CREATE TABLE IF NOT EXISTS offer_versions (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), family_id TEXT NOT NULL, version INTEGER NOT NULL,
 crop TEXT NOT NULL, variety TEXT NOT NULL, pack_kg INTEGER NOT NULL CHECK(pack_kg>0), price_paise BIGINT NOT NULL CHECK(price_paise>=0),
 eligibility TEXT NOT NULL, proof TEXT NOT NULL, channels TEXT NOT NULL, shortage_terms TEXT NOT NULL, booking_cutoff TEXT NOT NULL,
 delivery_cutoff TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('draft','published','closed')), author_id TEXT NOT NULL REFERENCES users(id),
 created_at BIGINT NOT NULL, UNIQUE(family_id,version), CHECK(booking_cutoff<=delivery_cutoff)
);
CREATE INDEX IF NOT EXISTS offer_versions_programme ON offer_versions(programme_id,state);
CREATE TABLE IF NOT EXISTS offer_sites (
 offer_id TEXT NOT NULL REFERENCES offer_versions(id), site_id TEXT NOT NULL REFERENCES pickup_sites(id), PRIMARY KEY(offer_id,site_id)
);
CREATE TABLE IF NOT EXISTS operator_bookings (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 user_id TEXT REFERENCES users(id), participant_ref TEXT NOT NULL, site_id TEXT NOT NULL REFERENCES pickup_sites(id),
 area TEXT NOT NULL, packs INTEGER NOT NULL CHECK(packs>0), barrier TEXT NOT NULL, language TEXT NOT NULL,
 contact_preference TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('farmer','assisted','existing')),
 review_status TEXT NOT NULL CHECK(review_status IN ('pending','eligible','ineligible')), cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN (0,1)),
 created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, UNIQUE(offer_id,participant_ref)
);
CREATE INDEX IF NOT EXISTS bookings_programme ON operator_bookings(programme_id,site_id,review_status);
CREATE INDEX IF NOT EXISTS bookings_user ON operator_bookings(user_id);
CREATE TABLE IF NOT EXISTS eligibility_decisions (
 id TEXT PRIMARY KEY, booking_id TEXT NOT NULL REFERENCES operator_bookings(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 status TEXT NOT NULL CHECK(status IN ('eligible','ineligible','pending')), reason_code TEXT NOT NULL,
 reviewer_id TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS funding_allocations (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 sponsor_ref TEXT NOT NULL, ceiling_packs INTEGER NOT NULL CHECK(ceiling_packs>0), ceiling_paise BIGINT NOT NULL CHECK(ceiling_paise>0),
 status TEXT NOT NULL CHECK(status IN ('proposed','approved','closed')), approved_by TEXT REFERENCES users(id), created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_commitments (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 supplier_ref TEXT NOT NULL, route TEXT NOT NULL CHECK(route IN ('ordinary','sponsored')), funding_id TEXT REFERENCES funding_allocations(id),
 qty INTEGER NOT NULL CHECK(qty>0), unit_cost_paise BIGINT NOT NULL CHECK(unit_cost_paise>=0), promised_date TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('proposed','confirmed','cancelled')), created_at BIGINT NOT NULL,
 CHECK((route='sponsored' AND funding_id IS NOT NULL) OR (route='ordinary' AND funding_id IS NULL))
);
CREATE TABLE IF NOT EXISTS stock_lots (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), commitment_id TEXT NOT NULL REFERENCES supplier_commitments(id),
 site_id TEXT NOT NULL REFERENCES pickup_sites(id), lot_ref TEXT NOT NULL, parent_lot_id TEXT REFERENCES stock_lots(id),
 released INTEGER NOT NULL CHECK(released IN (0,1)), received_date TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS stock_movements (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), lot_id TEXT NOT NULL REFERENCES stock_lots(id),
 kind TEXT NOT NULL CHECK(kind IN ('receipt','transfer_in','transfer_out','issue','return','damage','reconciliation_loss')),
 qty INTEGER NOT NULL CHECK(qty<>0), reference_id TEXT NOT NULL, reason TEXT NOT NULL,
 actor_id TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS stock_movements_lot ON stock_movements(lot_id);
CREATE TABLE IF NOT EXISTS plan_snapshots (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 revision BIGINT NOT NULL, facts TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS decision_records (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), snapshot_id TEXT NOT NULL REFERENCES plan_snapshots(id),
 route TEXT NOT NULL CHECK(route IN ('ordinary','combined')), ceiling INTEGER NOT NULL CHECK(ceiling>0), used INTEGER NOT NULL DEFAULT 0 CHECK(used>=0 AND used<=ceiling),
 approved_by TEXT NOT NULL REFERENCES users(id), reason TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)), created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS lot_reservations (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), booking_id TEXT NOT NULL REFERENCES operator_bookings(id),
 lot_id TEXT NOT NULL REFERENCES stock_lots(id), slot_id TEXT NOT NULL REFERENCES pickup_slots(id), decision_id TEXT REFERENCES decision_records(id),
 qty INTEGER NOT NULL CHECK(qty>0), issued INTEGER NOT NULL DEFAULT 0 CHECK(issued>=0), released INTEGER NOT NULL DEFAULT 0 CHECK(released>=0),
 expires_day TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, event_key TEXT NOT NULL UNIQUE,
 CHECK(issued+released<=qty)
);
CREATE INDEX IF NOT EXISTS lot_reservation_lookup ON lot_reservations(lot_id,slot_id,booking_id);
CREATE TABLE IF NOT EXISTS reservation_releases (
 id TEXT PRIMARY KEY, reservation_id TEXT NOT NULL REFERENCES lot_reservations(id), qty INTEGER NOT NULL CHECK(qty>0),
 reason TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, event_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS pickup_issues (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), reservation_id TEXT NOT NULL REFERENCES lot_reservations(id),
 qty INTEGER NOT NULL CHECK(qty>0), occurred_day TEXT NOT NULL, recorded_at BIGINT NOT NULL, timely INTEGER NOT NULL CHECK(timely IN (0,1)),
 actor_id TEXT NOT NULL REFERENCES users(id), event_key TEXT NOT NULL UNIQUE, offline INTEGER NOT NULL CHECK(offline IN (0,1))
);
CREATE TABLE IF NOT EXISTS pickup_returns (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), issue_id TEXT NOT NULL REFERENCES pickup_issues(id),
 qty INTEGER NOT NULL CHECK(qty>0), reusable INTEGER NOT NULL CHECK(reusable IN (0,1)), reason TEXT NOT NULL,
 actor_id TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, event_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS reconciliation_records (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), lot_id TEXT NOT NULL REFERENCES stock_lots(id),
 expected INTEGER NOT NULL, counted INTEGER NOT NULL CHECK(counted>=0), discrepancy INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('matched','open','resolved')), note TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES users(id),
 resolved_by TEXT REFERENCES users(id), resolution TEXT, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS expenses (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), commitment_id TEXT REFERENCES supplier_commitments(id),
 funding_id TEXT REFERENCES funding_allocations(id), category TEXT NOT NULL, amount_paise BIGINT NOT NULL CHECK(amount_paise>0),
 reference TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL, event_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS booking_updates (
 id TEXT PRIMARY KEY, booking_id TEXT NOT NULL REFERENCES operator_bookings(id), kind TEXT NOT NULL,
 message TEXT NOT NULL, created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS operation_events (
 event_key TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), kind TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outreach_checks (
 id TEXT PRIMARY KEY, programme_id TEXT NOT NULL REFERENCES programmes(id), offer_id TEXT NOT NULL REFERENCES offer_versions(id),
 area TEXT NOT NULL, barrier TEXT NOT NULL, evidence TEXT NOT NULL CHECK(evidence IN ('confirmed','possible','unknown')),
 action TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('open','resolved')), created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL
);
"""
