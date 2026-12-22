# KAVACH — Andhra Pradesh seed access pilot workspace

KAVACH is a connected, role-scoped seed distribution application being prepared for a single Andhra Pradesh pilot. It supports farmer bookings and operator-assisted intake, eligibility review, supplier and funding commitments, verified physical stock, allocation decisions, pickup, reconciliation and reporting. It is **not a deployed government service, a national rollout, or proof of measured impact**.

## Start here

The current application is the FastAPI service at **http://127.0.0.1:8000/**. Use `START_KAVACH.bat` on Windows, or from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
export KAVACH_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export OTP_DELIVERY=console
python -m backend.manage bootstrap-admin --email admin@example.com
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Use a stable secret across restarts. Console OTP is for synthetic local demo data only; never expose it publicly. The administrator signs in with OTP and provisions organizations/staff. Farmers create a separate verified account or sign in with their password. See [Windows and Docker setup](backend/README.md).

## Which generation matters?

| Component | Status | Location |
|---|---|---|
| Connected operational workspace | **Current application** | `backend/static/`, `backend/app.py`, `/api/v2` |
| Account access and organization provisioning | Active v1 infrastructure only | `/api/v1/auth/*`, `/api/v1/organizations`, `/api/v1/staff` |
| Original browser-only prototype | Historical demo; no real accounts or stock | `frontend/`, `/prototype` |
| Cyclone Nivar historical research | Archived scenario, not observed impact | [research/NIVAR_SIMULATION.md](research/NIVAR_SIMULATION.md), `data/`, `results/` |

Legacy v1 offer, stock, request, reserve, issue, plan and operational reporting endpoints have been removed from all environments. Old database tables are intentionally retained for non-destructive migration compatibility; there is no automatic conversion of legacy records to the V2 ledger. The public historical scenario endpoint remains separate.

## Demo workflow

1. Admin creates organization and programme, assigns staff roles.
2. Staff create pickup sites and slots, publish an offer.
3. A farmer requests seed; assisted intake is available at an operator desk.
4. Staff review eligibility and record supplier commitments, funding and verified receipts.
5. Supervisor approves a current allocation plan and reserves stock with consent.
6. Pickup staff record physical handover; outcome reports show persistent collections.

**Shared phones:** one verified contact identifies one account, with one self-booking per offer. Anyone able to receive OTPs on that contact can reset the account password. For multiple farmers sharing a phone, staff must create separate assisted bookings using distinct opaque participant references. This release does not implement independent household identities.

**Languages:** English and 22 additional selectable languages are available; non-English translations are beta, some text remains English, and native-speaker review is pending.

## Project structure

- `backend/app.py` — authentication, organizations, static UI and app lifecycle.
- `backend/operations.py` — V2 router composition.
- `backend/operations_{programmes,bookings,stock,pickup,reports}.py` — domain endpoints.
- `backend/operations_common.py` — shared authorization, calculations, ledger helpers.
- `backend/maintenance.py` — periodic authentication retention cleanup.
- `backend/db.py`, `operations_schema.py` — SQLite/PostgreSQL schema and transactions.
- `backend/openapi.json` — generated API contract; development Swagger at `/docs`.
- `.github/workflows/ci.yml` — SQLite, PostgreSQL and real-browser checks.

## Verification and pilot gates

See [test evidence](backend/TEST_RESULTS.md), [operational contract](backend/OPERATIONS_V2.md), and [account/security notes](backend/ACCOUNTS_AND_LANGUAGES.md). The pilot still requires real OTP delivery testing, validated proxy deployment, backups, privileged access security, native-language and accessibility review, operational acceptance and privacy/compliance sign-off before handling real farmer records.
