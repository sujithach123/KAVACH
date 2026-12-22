# V6 — Pilot-readiness changes

- Current connected app is the README entry point; historical Nivar documentation is preserved in research/NIVAR_SIMULATION.md. Prototype is explicitly a historical research/demo surface.
- Password attempts: 8 per contact/IP pair, 64 per contact, 40 per IP and 500 overall per 15 minutes; clear deployment proxy trust rules.
- Exact trusted IP addresses only, configured with KAVACH_TRUSTED_PROXY_IPS. The Docker and Windows launchers disable Uvicorn's own automatic proxy header interpretation.
- Shared phone limitation and operator-assisted workflow documented and shown in the farmer UI.
- Removed obsolete V1 operational endpoints, request schemas and obsolete workflow tests; retained legacy database tables to avoid destructive migrations, plus active V1 auth and provisioning endpoints.
- Periodic auth cleanup is enabled automatically, hourly by default and at startup; CLI remains available.
- Modular V2 routes: programmes/offers, bookings/allocation, funding/stock, pickup, and reports/outreach.
- Replaced national login claim with planned Andhra Pradesh pilot messaging; non-English language selections marked beta.
- Applied Ruff and Prettier; added repeatable formatter commands and CI.
- Fixed PostgreSQL audit-query handling of wildcard patterns found during integration testing.
- Regenerated OpenAPI: 58 V2 operations unchanged, 12 obsolete V1 operational paths removed.
- Verified SQLite, real PostgreSQL 17.12, Chromium, historical and connected UI tests. See backend/TEST_RESULTS.md for evidence and remaining field gates.

Existing database records are not migrated from V1 offer/booking tables into the V2 ledger. Do not treat archived simulation assumptions as operational outcomes.
