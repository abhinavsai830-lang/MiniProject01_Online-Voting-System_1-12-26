# Deployment and operations

## Local development

Copy `.env.example` to the project-root `.env` and set `DATABASE_URL`,
`SUPABASE_URL`, and `SUPABASE_AUDIENCE`. For Supabase Session Pooler, use a
psycopg 3 URL with TLS; reserved password characters must be URL-encoded. The
backend normalizes a standard PostgreSQL URL to psycopg 3 and requires TLS for
Supabase hosts. Compose uses the configured `DATABASE_URL` when present and
otherwise uses its local PostgreSQL service.

For Vite hot reload, create the project-root `.env.local` (not
`frontend/.env.local`) and set `VITE_SUPABASE_URL`,
`VITE_SUPABASE_PUBLISHABLE_KEY`, and `VITE_API_BASE_URL`. Compose builds take
these `VITE_` values from the project-root `.env`. The publishable key is public
and compiled into the static frontend; a legacy anon key is supported
temporarily. Never use a secret or service-role key in the browser. Review the
database target before starting the API or applying an Alembic migration. The
database volume persists local data. Do not use this Compose configuration or
fallback credentials in production.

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
