# KAVACH operational backend v2

## What changed
The authoritative operational system is now in `/api/v2`, backed by 23 new relational tables. The historical simulation and the original v1 demonstration remain separate; there is no automatic migration of old demonstration stock or farmer records into the new ledger. Authentication, organization provisioning and historical simulation continue using the compatible v1 routes. The obsolete v1 stock, booking, allocation and reporting endpoints are removed in every environment to prevent bypassing the ledger.

## Start
Follow the setup in `backend/README.md`. The service migrates schema versions 1, 2 and 3 automatically. For a local prototype use a new SQLite database, development console OTP and synthetic records. Open `http://127.0.0.1:8000/docs`. The OpenAPI contract is also supplied as `backend/openapi.json`. The integrated browser workspace at / calls v2 for operational records and v1 for authentication and account preferences. The original research prototype remains at /prototype. All v2 routes are callable through Swagger or any HTTP client, using the existing authentication cookie and the X-CSRF-Token from auth/me. Swagger does not inject CSRF automatically; use a client that supplies it.

## Operational workflow
1. Bootstrap the admin (trusted CLI). Create organization and provision operator/sponsor through v1. Operator signs in and creates programme, becoming programme supervisor.
2. Create sites, time slots, and offer terms. Publish offer. Later revisions create a new immutable version; existing bookings retain old terms.
3. Farmer signs in and lists available programmes/offers. Intake staff can create assisted requests with non-sensitive participant references. Supervisor imports existing verified commitments as protected demand. Reviewer records eligibility or requests clarification.
4. Record funding ceiling in paise and packs, approve it, then propose and confirm supplier commitment. Inbound quantities are advisory only. Inventory staff record verified physical delivery into a lot at an allowed site.
5. Compare ordinary and combined feasibility from live site-specific demand, received stock and free pickup capacity. Unreserved protected commitments are deducted before new allocations. Freeze a plan snapshot, then supervisor approves a feasible route.
6. Reserve specific lot quantities and a slot, with participant consent and idempotency key. New allocations require an active decision and remain within its ceiling. Existing commitments use ordinary stock and must be preserved first. Changed demand, supply, capacity or cost invalidates old approvals.
7. Pickup staff have site-specific register access. Record actual handover, including partial issue; offline paper records sync in atomic batches with stable event references. A duplicate identical event returns its original result. Conflicting event payloads return HTTP 409.
8. Supervisor can release outstanding quantities, cancel uncollected portions, record returns or close expired reservations after checking offline records. Reusable returns enter the ledger; non-reusable returns are immediately deducted. Returns do not silently reopen demand.
9. Inventory staff record transfers, damage or physical counts. Open reconciliation discrepancies block lot allocation and issue. Supervisor resolves verified shortages without impairing existing reservations. Surplus is not automatically added; verify provenance as a separate legitimate receipt.
10. Record actual expenditure and reference (no electronic payment). Record outreach gaps and resolution. Reports distinguish issued, returned, net and timely quantities, unresolved active demand, protected fulfilment and actual expenditure.
11. Close offers and programme once outstanding reservations and physical discrepancies are resolved. Audit records retain decisions and state changes.

## API contract
Base: `/api/v2/programmes/{pid}` except as specified. All authenticated mutations require CSRF header.

| Domain | Paths (relative to base) |
|---|---|
| Programme | POST /api/v2/organizations/{org_id}/programmes, GET /api/v2/programmes, POST /close |
| Staff | GET /staff, GET/POST /memberships, DELETE /memberships/{mid} |
| Sites & capacity | GET/POST /sites, GET/POST /slots, POST /slots/{sid}/close |
| Offers | GET/POST /offers, POST /offers/{oid}/publish, POST /offers/{oid}/close |
| Intake | POST /offers/{oid}/bookings, GET /api/v2/bookings/mine, GET /bookings, GET /bookings/{bid}/updates |
| Eligibility | POST /bookings/{bid}/review, GET /bookings/{bid}/eligibility |
| Funding | POST /offers/{oid}/funding, GET /funding, POST /funding/{fid}/approve |
| Suppliers | POST /offers/{oid}/commitments, GET /commitments, POST /commitments/{cid}/{confirm,delay,cancel,receipts} |
| Stock | GET /stock, GET /stock/{lid}/movements, POST /stock/{lid}/{transfer,damage,counts} |
| Planning | GET /offers/{oid}/plan, POST /offers/{oid}/snapshots, POST /snapshots/{sid}/approve, GET /decisions |
| Reservations | POST /bookings/{bid}/reservations, POST /reservations/{rid}/release, POST /reservations/expire, POST /bookings/{bid}/cancel |
| Collection | GET/POST /issues, GET /sites/{sid}/register, POST /offline-sync, POST /issues/{iid}/returns |
| Reconciliation | GET /reconciliations, POST /reconciliations/{rid}/resolve |
| Finance | GET/POST /expenses |
| Outreach | GET /outreach, POST /offers/{oid}/outreach, POST /outreach/{rid}/resolve |
| Accountability | GET /report, GET /audit |

See OpenAPI for payload schemas and response validation constraints. Use stable UUID-like event keys across retries for inventory, reservation, issue, return and expense writes. Use local India business dates (YYYY-MM-DD), integer quantities in packs, and integer monetary values in paise.

## Role boundaries
- Admin: provisions organizations/staff and can administer programmes.
- Programme supervisor: approvals, programme settings and ledgers.
- Reviewer: human eligibility review, applicant records.
- Intake: assisted bookings and outreach.
- Inventory: receipts, transfers, stock counts and supplier records.
- Pickup: only assigned site register and physical issue.
- Sponsor: programme-scoped aggregate reporting only; small cohorts suppressed (minimum five bookings).
- Farmer: own account bookings, own updates, publicly offered terms.

Staff membership is programme-scoped and revocable. No need to use Aadhaar, government identity numbers, financial credentials or personal documents in demo records.

## Invariants and explicit limitations
- Expected commitment is not physical inventory; reserved stock is not free stock. Supplier and funding ceilings are checked transactionally.
- Programme writes serialize using SQLite BEGIN IMMEDIATE or PostgreSQL advisory transaction locks. Idempotency keys also use cross-programme locking.
- Slot capacity counts prior issues and outstanding reservations; they cannot be reused just because pickup occurred.
- All input records use strict models; database constraints enforce nonnegative quantities and relationships.
- Programme status, offer version and physical site are checked before use. Expiry is deliberate after checking offline registers, not a destructive background job.
- Administrative decisions are recorded; there is no automated determination of identity, eligibility, or actual receipt.

## Deployment gates
This is an operational backend implementation, not a certified production service. Before live use: perform real-device and usability tests of the integrated frontend, including accessibility and browser interaction testing; test PostgreSQL schema, concurrency and failover; configure real providers and delivery/consent; implement privileged MFA, account recovery, retention/erasure, monitoring, backup/restore, per-route abuse controls, pagination and load testing. Programme closure is a supervisor action, not an audited financial closeout. Sponsor reporting needs a formal privacy review against longitudinal inference. No payment gateway, messaging campaign worker, external supplier ERP or automated contact resolution is included. Participant reconciliation across different booking channels or offer versions requires human review. No real farmer data was processed.
