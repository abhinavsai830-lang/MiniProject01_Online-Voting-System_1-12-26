# Architecture

## Scope and status

The project is a modular monolith for small institutional elections. It contains
a responsive public landing page, a Supabase-authenticated election workspace,
and a FastAPI backend with JWT verification, server-side authorization,
organization/election routes, transactional voting services, result publication,
and an initial Alembic revision. The development Supabase PostgreSQL connection
was verified and the initial schema migration was applied.

Live Supabase sign-in/JWKS behavior, production database controls, load testing,
operational recovery, and independent security review remain outstanding. Do
not use this implementation for real elections.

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

## Identity and authorization

The frontend uses Supabase Auth and the backend obtains signing keys from the
configured project's JWKS endpoint. The verifier validates signature, issuer,
audience, expiration, subject UUID, and an explicit ES256/RS256 allowlist.
Automated tests cover token validation, but end-to-end sign-in, live JWKS
rotation, and account/session lifecycle have not been verified. Membership roles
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
  turnout, publication, and audit reads.
- `app/api/v1/voting.py` and `app/services/elections.py`: ballot reads and
  transactional vote acceptance/result publication.
- `app/services/audit.py`: minimized application audit events.
- `app/models/entities.py` and `backend/alembic/`: SQLAlchemy schema and initial
  migration.

Repositories, CSV import, notifications, AI, and an authenticated frontend have
not been added.

## Decisions and constraints

1. Keep a modular monolith; do not introduce service infrastructure without
   measured need.
2. Store times as UTC instants and retain IANA timezone identifiers for display.
3. Use database constraints and transactions for election invariants; isolated
   PostgreSQL concurrency cases run in CI, while load and production validation
   remain outstanding.
4. Freeze candidates and eligibility at election opening.
5. Keep live turnout aggregate-only and gate candidate totals until publication.
6. Do not represent identity-separated ballot storage as cryptographic anonymity.
7. Treat production database controls, live provider-auth validation,
   operational recovery, and independent security review as release blockers.
