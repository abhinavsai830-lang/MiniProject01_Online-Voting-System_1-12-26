# Online Voting System

A modular monolith for small institutional elections, built with React, FastAPI,
SQLAlchemy, Alembic, and PostgreSQL.

> **Not production-ready:** The app includes Supabase sign-in, role-aware browser
> workflows, election APIs, and transactional ballot handling, but live provider
> credentials and PostgreSQL behavior have not been verified. Do not use this
> project for real elections or store real voter or ballot data.

## Workspace

- `frontend/` — responsive React/TypeScript landing page and authenticated election workspace (Vite).
- `backend/` — FastAPI API, SQLAlchemy domain models, and Alembic migration.
- `docs/` — architecture, privacy boundaries, threat model, deployment, and testing.
- `docker-compose.yml` — local PostgreSQL, API, and production-built frontend.
- `.env.example` — local configuration template; replace the Supabase project URL.

## Run locally

Prerequisites: Node.js 20.19+ or 22.12+, Python 3.11+, and Docker Desktop with
Docker Compose.

1. Copy `.env.example` to `.env`. Set `SUPABASE_URL` and `VITE_SUPABASE_URL` to
   your Supabase project URL, and set `VITE_SUPABASE_ANON_KEY` to its public anon
   key. Set the same URL for the backend and browser. The anon key is public;
   never put a Supabase service-role key in the frontend or commit secrets.
2. Install backend dependencies in a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e "backend[dev]"
   ```

3. Start the local database, then apply the schema migration:

   ```powershell
   docker compose up -d db
   Set-Location backend
   alembic upgrade head
   Set-Location ..
   ```

4. Start the API, PostgreSQL, and frontend:

   ```powershell
   docker compose up --build
   ```

5. Open `http://localhost:8080`. For frontend hot reload, instead run `npm ci` and
   `npm run dev` from `frontend/`; open `http://localhost:5173`.
6. API health and readiness are at `http://localhost:8000/health` and
   `http://localhost:8000/ready`. OpenAPI docs are at `http://localhost:8000/docs`.

The readiness endpoint checks database connectivity. Health only confirms that
the API process responds.

## Checks

From the workspace root:

```powershell
.\.venv\Scripts\pytest.exe backend\tests
.\.venv\Scripts\ruff.exe check backend
```

From `frontend/`:

```powershell
npm ci
npm run lint
npm run build
```

Backend unit tests use SQLite. PostgreSQL concurrency and migration integration
tests run only when an isolated `*_test` database and explicit cleanup opt-in are
configured; otherwise they are skipped. Docker runtime validation requires a
working Docker daemon.

## Implementation status

1. **Foundation — implemented:** responsive landing page, API health/readiness,
   local infrastructure, CI, and initial design documentation.
2. **Identity and authorization — core implemented:** Supabase sign-in and session
   handling in the browser, plus backend JWKS JWT verification and
   organization/election permission checks. Configure and test with a real
   Supabase project before use.
3. **Administration — core workflows implemented:** organization provisioning,
   membership, election setup, candidates, eligible voters, lifecycle, turnout, and audit
   APIs are implemented; the authenticated workspace covers setup, lifecycle,
   candidates, eligible voters, turnout, and results. CSV import is not
   implemented.
4. **Voting — core workflow implemented:** the browser supports eligibility
   checks, ballot submission, and nonrevealing receipts; the backend enforces
   election state, idempotency, and separate participation/ballot records.
   Dedicated PostgreSQL concurrency and migration tests are configured in CI;
   load and production-environment validation remain outstanding.
5. **Results and dashboards — core workflows implemented:** the workspace shows
   authorized turnout and published result snapshots.
6. **Hardening — incomplete:** production identity/database configuration,
   successful PostgreSQL integration runs, rate limiting, operational recovery,
   and independent security review remain release blockers.
7. **Optional services — not implemented:** notifications and AI are outside the
   current application.

This design separates participation records from ballot rows but does **not**
provide cryptographic anonymity. Timing, privileged access, and operational data
may permit correlation. Read the threat model before evaluating this project.
