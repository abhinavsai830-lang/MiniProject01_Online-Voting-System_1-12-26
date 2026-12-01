# Testing strategy

## Current automated checks

- Backend unit/API tests cover liveness/readiness, Supabase JWT verification
  (including signature, issuer, audience, expiry, and algorithm checks),
  authorization boundaries, results visibility, and transactional voting.
- Voting tests use SQLite and cover receipt privacy, duplicate submissions,
  idempotent retries, invalid candidates, rollback, and late votes.
- PostgreSQL integration tests exercise concurrent same-key retries, competing
  ballots, and migration upgrade/downgrade. CI provisions a dedicated `*_test`
  database; local runs skip these tests unless explicitly enabled.
- Ruff checks the backend.
- Frontend workspace tests cover ballot confirmation gating, API failure
  messaging, and retry idempotency.
- CI runs backend tests/lint and frontend tests/lint/build. PostgreSQL integration
  tests use the isolated CI test database and do not target the development
  Supabase database.

## Required before election functionality is relied upon

- Keep migration upgrade/downgrade checks running against isolated PostgreSQL
  test schemas. The initial migration has also been applied to the development
  Supabase database after a read-only empty-schema preflight.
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
- Exercise live JWKS key rotation and the configured Supabase project.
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
