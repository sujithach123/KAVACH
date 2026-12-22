> **Version 2:** Read [OPERATIONS_V2.md](OPERATIONS_V2.md) for the authoritative operational API. The integrated workspace at / uses V2 for operations. Legacy v1 operational routes have been removed in all environments.
# KAVACH connected backend

This is a running FastAPI backend with API-connected UI, database migrations, password sign-in and email/SMS OTP authentication, role permissions, audited operational workflows and deterministic Nivar simulation. It is **not yet certified production-ready**. The original static frontend remains at /prototype.

## Quick start (Windows PowerShell)

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
$env:KAVACH_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
$env:OTP_DELIVERY = "console"
python -m backend.manage bootstrap-admin --email admin@example.com
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open http://127.0.0.1:8000. Select **Sign in with OTP** for the bootstrapped administrator. In **console development mode only**, the code appears in the server terminal. Use Create account for a new farmer contact; OTP verifies the registration before password storage. Use the bootstrapped admin contact for the administrator view; the CLI only allows one bootstrap admin. Use the administrator view to create an organization and provision staff. Staff must verify their own contact before access. Configure outgoing delivery before inviting real users.

Linux / macOS: use `source .venv/bin/activate`, then `export KAVACH_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"` and `export OTP_DELIVERY=console` instead of PowerShell assignments. Keep the secret stable across restarts. Do not use console OTP mode on a network-facing server.

Swagger UI is at /docs in development. /health checks the database. `python -m unittest discover -s backend/tests -v` runs tests against temporary SQLite. The historical simulation tests continue to use the original test suite.

## PostgreSQL integration environment

Copy .env.example to .env. Set a generated KAVACH_SECRET and POSTGRES_PASSWORD (URL-safe random hex), and choose OTP_DELIVERY. Then `docker compose up --build`. This local configuration binds the API to loopback only. Bootstrap with:

```
docker compose exec api python -m backend.manage bootstrap-admin --email you@example.com
```

The database is stored in the compose volume. The code uses PostgreSQL transaction-scoped advisory locks for offer mutations and OTP rate enforcement. SQLite uses BEGIN IMMEDIATE for writes. See TEST_RESULTS.md for local integration evidence; CI also exercises PostgreSQL 17 with isolated schemas.

## Actual OTPs (no fake production codes)

Set `OTP_DELIVERY=provider`. Configure one or both channels:

- Email: SMTP_HOST, SMTP_PORT (587 STARTTLS or 465 implicit TLS), SMTP_USER, SMTP_PASSWORD, SMTP_FROM. Use a provider-authorized sender plus domain verification where applicable.
- SMS: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_MESSAGING_SERVICE_SID. Configure the sender and approved messaging routes/templates, including India-specific requirements when applicable.

The server creates a cryptographically random 6-digit code, stores a keyed digest (not plaintext), expires after 5 minutes and consumes it on successful verification. It limits resend frequency, per-contact sends, per-IP sends, global sending and verification attempts. A provider failure invalidates the challenge; the API never returns the code. Live deliverability depends on provider account setup and has not been exercised in our tests (tests use an injected in-memory delivery sink).

Farmers can register with a password after OTP verification, sign in with a password or existing-account OTP, and reset a password with verified OTP. Staff retain OTP-only sign-in and cannot create password credentials through the farmer interface. A legacy passwordless account-creation API remains for compatibility; the new UI uses separate account registration. Sessions are random opaque tokens with keyed hashes in the database, an absolute 12-hour expiry and server-side revocation; the browser uses HttpOnly, SameSite=Strict cookies, Secure in production. Mutating authenticated requests also require a CSRF token. New users cannot choose their roles. Staff provisioning is restricted to admin; only verified contacts can sign in. No plaintext password is stored.

## API contract

Legacy prefix /api/v1 (authentication and organization provisioning are reused by the integrated workspace; operational workflows use V2).

- Auth: POST /auth/otp/start, POST /auth/otp/verify, POST /auth/password/setup, POST /auth/password/login, PUT /auth/language, GET /auth/me, POST /auth/logout.
- Admin: GET/POST /organizations, POST /staff.
- Historical scenario: GET /simulation (public, hypothetical, no private records).
- Operational workflows: exclusively /api/v2; see [OPERATIONS_V2.md](OPERATIONS_V2.md).

Pass X-CSRF-Token for authenticated mutations. V2 idempotent writes use event_key; reuse the same key and payload on retries.

Human eligibility review is an explicit action, not an algorithm classifying tenancy. Role checks restrict staff to their organization; sponsor only sees aggregate outcomes, farmer only their own request records. The integrated UI calls the V2 operational API directly, not localStorage. Actual handover is recorded only against a reservation, with an actual date and confirmation. No real payment processing is included.

## Production deployment checklist

1. Use a managed PostgreSQL with private networking, TLS and tested point-in-time backups. Apply schema migrations before releasing; the initial schema is versioned but further migrations and rollback procedures need an operational process.
2. Generate secrets in a secrets manager, not checked into Git. Set KAVACH_ENV=production, HTTPS PUBLIC_ORIGIN and OTP_DELIVERY=provider. Production startup rejects SQLite, insecure origin or missing real delivery configuration.
3. Run the container behind an HTTPS reverse proxy. Set KAVACH_TRUSTED_PROXY_IPS to the exact IP addresses of trusted proxy peers, comma-separated (blank trusts none). Start Uvicorn with --no-proxy-headers so only the application middleware interprets X-Forwarded-For. The proxy must overwrite untrusted incoming forwarded headers and the app must not be publicly reachable except via that proxy. Never use a wildcard. Configure proxy request/body limits, abuse protections and availability controls. Use a dedicated restricted DB account.
4. Privileged admin/operator authentication should be upgraded to phishing-resistant MFA/SSO before live farmer records. SMS OTP is not a sufficient high-assurance factor. Review account recovery, staff invitation revocation, account disable and organization membership lifecycle.
5. Run real PostgreSQL concurrency/load tests, browser accessibility, security review and dependency scanning. Configure telemetry, alerting, incident recovery, vendor compliance, data retention and deletion. Authentication cleanup runs at startup and hourly (AUTH_CLEANUP_INTERVAL_SECONDS). The same cleanup can be invoked manually with `python -m backend.manage cleanup-auth`; logs report failures and the worker retries at the next interval.
6. Verify real SMTP/SMS delivery and regulatory/consent requirements. Conduct authorized pilot testing before collecting any real farmer data. Never enter sensitive data into demonstration fields.

Known limitations: bounded list results (no cursor pagination yet), no actual payments or external inventory integration, no multilingual translation of operator-entered dynamic content,  no admin/staff revocation UI, no field audits. The original static site remains a separate demo; deploy this Python service separately to connect actual persistent operations.

## Regression tests and maintenance

Password login enforces 8 attempts per contact/IP pair, 64 per contact across IPs, 40 per IP, and 500 globally per 15 minutes. A single stranger on a separate IP cannot exhaust the pair for the legitimate user; distributed abuse or shared IPs can still hit aggregate limits. OTP recovery has separate throttles. Monitor for abuse and support operator-assisted recovery.

The periodic retention job deletes expired sessions, and challenges/rate events older than the one-day retention window. It does not modify operational bookings or stock.

```bash
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
# Use a disposable PostgreSQL test DB, never the production or pilot database:
KAVACH_TEST_POSTGRES_URL=postgresql://user:password@127.0.0.1:5432/testdb python -m unittest discover -s backend/tests -v
python -m playwright install chromium
python backend/browser_tests/test_connected.py
python backend/browser_tests/test_frontend_api.py
python -m ruff format --check backend frontend/build_frontend.py kavach_simulation.py tests
npm ci
npm run format:check
```
The PostgreSQL tests create and drop unique schemas within the specified test database. The database role needs CREATE SCHEMA permission.
