# Architecture

## Scope and status

The project is a modular monolith for small institutional elections. It contains
a responsive public landing page, a Supabase-authenticated election workspace,
and a FastAPI backend with JWT verification, server-side authorization,
organization/election routes, transactional voting services, result publication,
and Alembic schema migrations. The development Supabase PostgreSQL connection
was verified and all migrations through `20261202_03` were applied.

A real development-account registration/login flow and backend access-token
verification were previously exercised. Automated auth tests mock Supabase and
use synthetic signing keys; live JWKS key rotation, production database
controls, load testing, operational recovery, and independent security review
remain outstanding. Do not use this implementation for real elections.

```text
Browser (React + TypeScript; Supabase Auth and authenticated workspace)
    | REST / CORS
FastAPI modular monolith
    +-- API validation and schemas
    +-- Supabase JWKS JWT verification
    +-- organization/election authorization
    +-- application services
    +-- SQLAlchemy domain models
    |
PostgreSQL (verified Supabase development database; local Compose also supported)
```

Business rules live primarily in `backend/app/services/`; API handlers apply
request-level permission checks and coordinate persistence. The browser never
writes directly to the database. Direct SQLAlchemy connections do not inherit
Supabase/PostgREST row-level security.

Production-mode API startup requires explicit HTTPS Supabase and CORS URLs,
trusted hosts, and a remote PostgreSQL URL with TLS. API responses add baseline
security headers and production HSTS. These safeguards do not configure a
production host, secret store, database role, rate limiting, or ingress.

## Identity and authorization

The frontend uses Supabase Auth and the backend obtains signing keys from the
configured project's JWKS endpoint. The verifier validates signature, issuer,
audience, expiration, subject UUID, and an explicit ES256/RS256 allowlist.
Automated tests cover token validation with synthetic signing keys. A real
development-account registration/login and backend token-verification flow was
previously exercised; live JWKS rotation remains unverified. Membership roles
are read from application tables, not client-controlled user metadata.

Organization membership and election-manager assignment are checked for each
protected resource operation. Platform organization provisioning is limited to
the server-configured platform-admin subject UUID. The database does not yet
enforce equivalent identity-aware row policies or least-privilege grants.

## Implemented module boundaries

- `app/security/auth.py`: verified token to application principal.
- `app/services/authorization.py`: profile, membership, role, and election scope.
- `app/api/v1/organizations.py`: organization and membership administration.
- `app/api/v1/elections.py`: election lifecycle, candidates, eligibility,
  turnout, publication, CSV voter import, and audit reads.
- `app/api/v1/audit.py` and `app/services/audit.py`: scoped audit history,
  redaction, and append-only migration support.
- `app/api/v1/notifications.py` and `app/services/notifications.py`: private
  persistent in-app notifications and read state.
  - `app/security/rate_limit.py`: Redis-backed shared request limits for
    high-impact voting and administration routes; production fails closed when
    the shared limiter is unavailable.
- `app/api/v1/voting.py` and `app/services/elections.py`: ballot reads and
  transactional vote acceptance/result publication.
- `app/services/audit.py`: minimized application audit events.
- `app/models/entities.py` and `backend/alembic/`: SQLAlchemy schema and initial
  migration.

CSV import matches existing active profiles and does not create Supabase
accounts. In-app notifications are persisted for eligibility and election
lifecycle/result events. The development database has recipient-scoped
notification RLS and Realtime publication membership from revision
`20261202_03`; authenticated isolation and delivery remain to be smoke-tested.
No ballot, choice, or voter-linked vote event is published. Email delivery and
AI have not been added. The development frontend supports email/password registration and sign-in; the
Supabase Dashboard must permit the configured redirect URL, and live account
registration/login was previously exercised for a development account.

## Election transaction ordering and lifecycle

Election configuration mutations, lifecycle changes, result publication, and
ballot acceptance serialize on the election row using `SELECT ... FOR UPDATE`.
The row is refreshed after acquiring the lock. The transaction then checks the
current state and UTC start/end instants before accessing or changing related
candidate, manager, eligibility, participation, and ballot rows. Ballot
acceptance locks the election first and then the voter's eligibility row;
configuration mutations also lock the election before related rows. The
transaction retains its locks through commit, or releases them on rollback.

Scheduled opening/closing state and corresponding audit events are synchronized
lazily when relevant API endpoints access an election. No background scheduler
is implemented, so a persisted status transition is not guaranteed at the exact
scheduled second. Vote acceptance checks the configured start/end instants
directly and does not rely solely on the stored status.

## Decisions and constraints

1. Keep a modular monolith; do not introduce service infrastructure without
   measured need.
2. Store times as UTC instants and retain IANA timezone identifiers for display.
3. Use database constraints and transactions for election invariants; CI is
   configured to run isolated PostgreSQL concurrency cases, while load and
   production validation remain outstanding.
4. Freeze candidates and eligibility at election opening.
5. Keep live turnout aggregate-only and gate candidate totals until publication.
6. Do not represent identity-separated ballot storage as cryptographic anonymity.
7. Treat production database controls, live provider-auth validation,
   operational recovery, and independent security review as release blockers.
