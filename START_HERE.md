# KAVACH — integrated full-stack workspace (V6 pilot-readiness hardening)

One repository contains the connected UI, operational backend, database migrations, historical simulation, API docs, automated tests and Docker setup.

## Quick start on Windows (local development)
1. Install Python 3.11 or 3.12 if needed.
2. Extract this ZIP, open the KAVACH-Simulation directory, then double-click `START_KAVACH.bat`.
3. On first launch, provide the email for the local administrator when prompted. Open **http://127.0.0.1:8000** in your browser.
4. Choose **Sign in with OTP** for that administrator email. In local development the OTP appears in the server terminal. **This is not a live SMS/email service.**
5. Create an organization and programme, add a pickup location and slot, and publish an offer. Provision operator/sponsor accounts from Administration and assign programme roles in Team. A new farmer selects Create account, verifies a different email or mobile, chooses a password and submits a booking. Returning farmers use password login or existing-account OTP.
6. Staff can review the booking, record supplier commitments and stock receipts, approve allocation, reserve a lot, and record physical pickup. Dashboard data is persistent in the local database.

The Windows launcher installs Python dependencies from PyPI when the virtual environment is first created. Internet access is needed for that installation. It binds to loopback only.

## Manual launch (any platform)
Follow `backend/README.md`. The normal application address is `http://127.0.0.1:8000/`. Do not double-click HTML files for the connected app, since they require the server. `/prototype` opens the original standalone research simulation and `/docs` is the development API contract.

## Design skill
Impeccable is included project-locally; see `IMPECCABLE_INSTALLATION.md`, `PRODUCT.md` and `DESIGN.md`. The app does not require the skill engine to run.

## Project layout
- backend/static/ — integrated web UI (HTML, CSS, JavaScript).
- backend/ — FastAPI backend, auth, database, operational API and migrations.
- frontend/ — original research/simulation interface, preserved separately.
- backend/openapi.json — combined API contract.
- backend/OPERATIONS_V2.md — operational workflow and permissions.
- backend/TEST_RESULTS.md — actual verification evidence and remaining gates.
- compose.yaml, Dockerfile — local PostgreSQL/container setup.
- data/, results/, kavach_simulation.py — historical simulation and outputs.

## What was verified
See backend/TEST_RESULTS.md for the current verification evidence. The CI workflow runs SQLite, PostgreSQL and browser checks.

This is an integrated development system, not a certified live production deployment. Real OTP providers, production PostgreSQL infrastructure testing, further security hardening, accessibility, browser QA, backups and deployment remain required before processing real farmer data.
