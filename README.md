# Online Voting System

A modular monolith for small institutional elections, built with React, FastAPI,
SQLAlchemy, Alembic, and PostgreSQL.

> **Not production-ready:** The development Supabase PostgreSQL connection and
> initial schema migration have been verified. A real development-account
> registration/login flow and backend access-token verification were previously
> exercised. Automated auth tests use mocked Supabase behavior and synthetic
> signing keys; live JWKS key rotation, production deployment, external
> Realtime/RLS verification, database recovery, and independent security review
> remain unverified. Do not use this project for real elections or store real
> voter or ballot data.

## Workspace

- `frontend/` — responsive React/TypeScript landing page and authenticated election workspace (Vite).
- `backend/` — FastAPI API, SQLAlchemy domain models, and Alembic migration.
- `docs/` — architecture, privacy boundaries, threat model, deployment, and testing.
- `docker-compose.yml` — local PostgreSQL, API, and production-built frontend.
- `.env.example` — safe configuration template for backend, Compose, and frontend build settings.

## Run locally

Prerequisites: Node.js 20.19+ or 22.12+, Python 3.11+, and Docker Desktop with
Docker Compose.

1. Copy `.env.example` to the project-root `.env` and configure `DATABASE_URL`,
   `SUPABASE_URL`, and `SUPABASE_AUDIENCE`. For Supabase Session Pooler, use the
   supplied connection details with the `postgresql+psycopg://` scheme and
   `sslmode=require`; URL-encode reserved characters in the database password.
   A plain `postgresql://` URI is normalized to psycopg 3. The backend requires
   TLS for Supabase hosts, uses a five-connection-per-process pool, and has
   connection and pool-acquisition timeouts.
2. For Vite development, create the project-root `.env.local` (not
   `frontend/.env.local`) and set `VITE_SUPABASE_URL`,
   `VITE_SUPABASE_PUBLISHABLE_KEY`, and `VITE_API_BASE_URL`. Set the Supabase URL
   to the same project in both files. The frontend prefers a Supabase
   publishable key; `VITE_SUPABASE_ANON_KEY` remains a temporary legacy fallback.
   Service-role and secret keys are rejected as browser credentials. For Docker
   Compose builds, set the frontend `VITE_` values in the root `.env`, which
   Compose passes as build arguments.
   In the Supabase Dashboard, enable Email signups under Authentication
   providers and configure Authentication URL settings with the local frontend
   origin (`http://localhost:5173`) as the Site URL and an allowed redirect URL.
   Add any other development or deployed frontend origins before using them.
   The registration form handles projects that require email confirmation.
   Organization creation is intentionally restricted: after the first account
   registers, a trusted operator must set `PLATFORM_ADMIN_USER_ID` in the
   project-root `.env` to that account's UUID shown in the empty workspace, then
   restart the API. See [first platform administrator setup](docs/deployment.md#first-platform-administrator).
   No Supabase connection is attempted until the API is started; review the
   database target before starting it or applying a migration.
3. Install backend dependencies in a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e "backend[dev]"
   ```

4. Start the local database, then apply the schema migration:

   ```powershell
   docker compose up -d db
   Set-Location backend
   alembic upgrade head
   Set-Location ..
   ```

5. Start the API, PostgreSQL, and frontend:

   ```powershell
   docker compose up --build
   ```

6. Open `http://localhost:8080`. For frontend hot reload, instead run `npm ci` and
   `npm run dev` from `frontend/`; open `http://localhost:5173`.
7. API health and readiness are at `http://localhost:8000/health` and
   `http://localhost:8000/ready`. OpenAPI docs are at `http://localhost:8000/docs`.

The readiness endpoint checks database connectivity and, when configured,
Redis. Production requires shared Redis for rate limiting. Health only confirms
that the API process responds.

## Checks

From the workspace root:

```powershell
.\.venv\Scripts\pytest.exe backend\tests
.\.venv\Scripts\ruff.exe check backend
```

From `frontend/`:

```powershell
npm ci
npm test
npm run lint
$env:VITE_API_BASE_URL = "https://api.example.invalid"
npm run build
Remove-Item Env:VITE_API_BASE_URL
```

Backend unit tests use SQLite. PostgreSQL concurrency and migration integration
tests run only against an isolated `*_test` database with explicit cleanup
opt-in; local runs are skipped without it. CI provisions a dedicated PostgreSQL
test database. Scheduled-election lifecycle state and audit events are
synchronized lazily by API access; there is no background scheduler and no
guarantee of a persisted transition at the exact scheduled second. Ballot
acceptance still checks the configured UTC start and end instants. The
development Supabase schema was migrated through Alembic head `20261202_03`
after a read-only empty-schema preflight. Docker runtime validation requires
a working Docker daemon.

Production builds reject a missing or non-HTTPS/localhost API URL. Local
Compose explicitly opts into a local-only target. See
[deployment instructions](docs/deployment.md) for Vercel, Render, Redis,
Supabase migration, Realtime, and recovery configuration.

## Implementation status

1. **Foundation — implemented:** responsive landing page, API health/readiness,
   local infrastructure, CI, and initial design documentation.
2. **Identity and authorization — core implemented:** Supabase sign-in and session
   handling in the browser, plus backend JWKS JWT verification and
   organization/election permission checks. Development database connectivity is
   verified. A real development-account registration/login and token-verification
   flow was previously exercised; automated auth tests mock Supabase and use
   synthetic signing keys. Live JWKS key rotation has not been exercised.
3. **Administration — core workflows implemented:** organization provisioning,
   membership, election setup, candidates, eligible voters, lifecycle, turnout,
   and audit APIs are implemented. The workspace includes organization-wide
   audit filtering and pagination for administrators and auditors. The
   append-only audit, notification, and recipient-RLS/Realtime migrations are
   applied to the development database. Managers can preview and
   confirm a validated CSV voter import against existing active profiles.
4. **Voting — core workflow implemented:** the browser supports eligibility
   checks, ballot submission, and nonrevealing receipts; the backend enforces
   election state, idempotency, and separate participation/ballot records.
   CI is configured to run PostgreSQL concurrency and migration tests, but this
   uncommitted worktree has not been validated by GitHub Actions. Load and
   production-environment validation remain outstanding.
5. **Results and dashboards — core workflows implemented:** the workspace shows
   authorized turnout and published result snapshots.
6. **Notifications — in-app core implemented:** election scheduling/opening/
   closing, results publication, and voter eligibility changes create private
   in-app notifications. Users can list, paginate, and mark their own
   notifications read. The notification migration is applied to the
   development database; recipient isolation and Realtime delivery still need
   an authenticated live smoke test. Email delivery is not implemented.
7. **Hardening — partial:** production startup requires HTTPS origins/hosts,
   TLS PostgreSQL, and shared TLS Redis; high-impact routes have distributed
   rate limits. Supabase Auth provider limits, a least-privilege runtime
   database role, operational recovery, and independent security review remain
   release blockers.
8. **Optional services — partial:** recipient-scoped notification Realtime is
   implemented and its migration is applied to the development database;
   authenticated external RLS and live delivery have not been verified. The AI
   assistant is not implemented.

This design separates participation records from ballot rows but does **not**
provide cryptographic anonymity. Timing, privileged access, and operational data
may permit correlation. Read the threat model before evaluating this project.
#   M i n i P r o j e c t 0 1 _ O n l i n e - V o t i n g - S y s t e m _ 1 - 1 2 - 2 6  
 #   M i n i P r o j e c t 0 1 _ O n l i n e - V o t i n g - S y s t e m _ 1 - 1 2 - 2 6  
 