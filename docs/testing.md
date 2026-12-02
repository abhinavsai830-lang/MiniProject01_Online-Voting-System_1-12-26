# Testing strategy

## Current automated checks

- Backend unit/API tests cover liveness/readiness, Supabase JWT verification
  (including signature, issuer, audience, expiry, and algorithm checks) using
  synthetic signing keys and mocked provider behavior, authorization
  boundaries, results visibility, and transactional voting.
- Voting tests use SQLite and cover receipt privacy, duplicate submissions,
  idempotent retries, invalid candidates, rollback, and late votes.
- PostgreSQL integration tests exercise concurrent same-key retries, competing
  ballots, result publication, election-configuration races against ballot
  opening, named constraint diagnostics, and migration upgrade/downgrade. CI
  provisions a dedicated `*_test` database; local runs skip these tests unless
  explicitly enabled.
- Ruff checks the backend.
- Frontend workspace tests cover ballot confirmation gating, API failure
  messaging, retry idempotency, and organization audit filtering UI.
- Audit API tests cover role restrictions, tenant/election scoping, filtering,
  pagination, time-zone validation, and sensitive metadata redaction. The
  isolated PostgreSQL migration test verifies audit update/delete rejection.
- CSV import tests cover real existing-profile matching, preview/confirmation,
  invalid rows, no-partial-write behavior, and manager authorization.
- Notification tests cover recipient isolation, unread state, and read
  acknowledgment. Election and voter changes create notifications in the same
  database transaction. A frontend test verifies the Realtime subscription is
  filtered to the authenticated recipient. CI tests migration structure on
  PostgreSQL, but its non-Supabase service does not exercise the conditional
  `auth.uid()`/publication branch; live Supabase RLS and Realtime validation
  remain required.
- Rate-limit policy tests cover vote, voter-import, and administration scopes.
  Middleware returns 429 with `Retry-After`, fails closed when Redis is
  unavailable in production, and HMACs bearer-token fingerprints or client
  addresses before storing keys.
- CI runs backend tests/lint and frontend tests/lint/build. PostgreSQL integration
  tests use the isolated CI test database and do not target the development
  Supabase database. A real development-account registration/login flow and
  backend access-token verification were previously exercised; automated auth
  tests do not contact Supabase, and live JWKS key rotation remains unverified.

## Required before election functionality is relied upon

- Keep migration upgrade/downgrade checks running against isolated PostgreSQL
  test schemas. All migrations through `20261202_03` have been applied to the
  development Supabase database after a read-only empty-schema preflight.
- Run PostgreSQL integration checks locally only against a dedicated disposable
  database whose name ends in `_test`. The tests create and drop a uniquely named
  schema, guarded by `ALLOW_TEST_DATABASE_SCHEMA_CLEANUP=1`:

  ```powershell
  $env:TEST_DATABASE_URL = "postgresql+psycopg://voting:password@localhost:5432/online_voting_test"
  $env:ALLOW_TEST_DATABASE_SCHEMA_CLEANUP = "1"
  .\.venv\Scripts\pytest.exe backend\tests\integration
  ```

- Validate PostgreSQL transaction rollback and production-like concurrency
  independently; CI's integration cases do not replace separate load testing.
- Exercise live JWKS key rotation; the previously exercised development-account
  flow does not verify provider key rotation.
- Apply migration `20261202_03` in the intended Supabase environment before
  enabling browser Realtime for notifications; confirm `authenticated` has
  recipient-only `SELECT` through the policy and the table is in the
  `supabase_realtime` publication.
- Expand HTTP-level authorization tests for unauthenticated callers, role
  boundaries, election scope, and cross-organization IDOR.
- Reconcile result totals against accepted ballots and review result-publication
  access control.
- Verify that logs, audit events, receipts, and APIs do not associate candidate
  choice with voter identity.
- Run separate load tests against an isolated test database; never use production
  data.

Passing the current suite is not evidence of election security, privacy,
PostgreSQL concurrency safety, or production readiness.
