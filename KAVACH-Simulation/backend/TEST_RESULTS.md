# V6 pilot-readiness verification

Executed **21 December 2026** with synthetic records in disposable databases and injected OTP delivery. No real farmer data, provider SMS or email was used.

| Check | Result |
|---|---|
| SQLite backend regression suite | PASS — 20/20 |
| PostgreSQL 17.12 backend regression suite | PASS — 20/20, isolated schemas on a real local PostgreSQL server |
| Historical simulation regression suite | PASS — 3/3 |
| Historical prototype Node model/view tests | PASS |
| Live FastAPI + Node frontend renderer/handlers | PASS — ten staff screens, farmer views and persistent net collection of five |
| Real headless Chromium (Playwright) | PASS — mobile login warning and beta selector; desktop OTP, admin setup, farmer registration, request, review, receipt, plan approval, reservation, pickup and persisted collection |
| Ruff format check | PASS — 33 Python files in application, tests and model |
| Prettier format check | PASS — application JavaScript, translations and two Node test files |
| API contract comparison | PASS — all 58 original V2 operations preserved; 12 obsolete V1 operational paths removed |

The PostgreSQL integration run initially exposed a literal percent in the audit query that psycopg interpreted as an invalid placeholder. The pattern is now a bound parameter; the full PostgreSQL and SQLite suites passed after correction.

## Added coverage

- A stranger exhausting the eight-attempt contact/IP pair cannot block a correct password from another IP.
- Trusted reverse-proxy forwarding separates clients; untrusted forwarded addresses cannot bypass throttling; wildcard proxy configuration rejected.
- Aggregate per-contact throttle remains finite.
- Lifespan cleanup deletes stale rate events, expired sessions and old challenges while retaining valid records.
- Removed V1 operations are absent from OpenAPI and return 404.
- Shared-contact self-booking remains one per offer; distinct assisted participant references can be booked independently.
- Existing authorization, concurrent stock allocation, atomic offline rollback, stale plan detection, idempotency, funding and stock controls, account recovery, translations and isolation tests remain.

## Continuous integration

The repository includes a GitHub Actions workflow for SQLite, PostgreSQL 17, real Chromium, model tests and formatting. Local equivalents were run successfully. The workflow is included but has not been executed on GitHub itself; push the repo and check the Actions tab.

## Remaining pilot gates

Real provider OTP and deployment proxy configuration, production PostgreSQL infrastructure, load and abuse testing, backup/restore, privileged authentication (MFA/SSO), incident response, privacy/compliance review, native-language validation and real-device accessibility remain required. The Impeccable engine context command timed out; Chromium tested the described workflows but no full visual certification was performed. Sharing a phone still shares an account and OTP recovery; assisted intake is the documented workaround, not independent shared-phone identity management. A distributed attacker can still exhaust the intentionally looser contact-wide cap. This is a pilot candidate, not a certified production service.
