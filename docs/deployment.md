# Deployment and operations

## Local development

Copy `.env.example` to `.env` and set the local PostgreSQL password consistently
in `DATABASE_URL` and `POSTGRES_PASSWORD`. Set `SUPABASE_URL` and
`VITE_SUPABASE_URL` to the same Supabase project and configure
`VITE_SUPABASE_ANON_KEY` before using protected operations. The browser anon key
is compiled into the static frontend and is public by design; never use a
service-role key there. Start PostgreSQL with `docker compose up -d db`, apply the
Alembic revision from `backend/`, then run `docker compose up --build`. Start the
Vite frontend separately from `frontend/` when hot reload is needed. The database
volume persists local data. Do not use this Compose configuration or fallback
credentials in production.

## Production requirements (not yet implemented/configured)

- Use separate staging and production Supabase projects and a managed secret store.
- Terminate TLS at a trusted ingress; configure explicit CORS origins, trusted hosts, and request limits.
- Use a least-privilege PostgreSQL role and test actual authorization behavior with direct SQLAlchemy connections; PostgREST RLS is not automatically applied.
- Apply Alembic migrations through a reviewed release step with backups and rollback/forward-fix plan. The API image does not run migrations at startup; add a deliberate migration job to the release process.
- Configure application logs as JSON and ensure request metadata never includes credentials, ballot contents, or request bodies.
- Configure structured logs, correlation IDs, redaction, metrics, error alerts, and database health monitoring.
- Enable automated encrypted backups and rehearse point-in-time recovery to an isolated environment.
- Pin frontend and backend dependencies and retain lockfiles; run tests, static checks, dependency/security scans, and production builds in CI.
- Rehearse staging release and rollback. Have independent election-security reviewers assess critical findings before real elections.
- The GitHub Actions workflow must be at the root of this project's own repository to run; the current workspace is nested under a different Git repository.

## Recovery

Backups, retention, recovery point/time objectives, key recovery, and election evidence restoration policy remain undecided. Define and test them before production. Restoring election data must preserve ballot/participation consistency and published result history; never validate recovery against production by running destructive tests.
