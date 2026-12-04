# Deployment and operations

## Local development

Copy `.env.example` to the project-root `.env` and set `DATABASE_URL`,
`SUPABASE_URL`, and `SUPABASE_AUDIENCE`. For Supabase Session Pooler, use a
psycopg 3 URL with TLS; reserved password characters must be URL-encoded. The
backend normalizes a standard PostgreSQL URL to psycopg 3 and requires TLS for
Supabase hosts. Compose uses the configured `DATABASE_URL` when present and
otherwise uses its local PostgreSQL service.

### First platform administrator

Newly registered users do not receive organization or administrator access
automatically. To bootstrap a local instance, sign in with the intended trusted
operator account, copy its account ID from the no-organization workspace, and
set `PLATFORM_ADMIN_USER_ID` to that UUID in the backend's project-root `.env`.
Restart the API and refresh the workspace. The configured user can then create
an organization and becomes its organization administrator. Add other users
only after they register and sign in; use their account UUIDs to grant
organization roles. Never make this setting client-controlled or set it to an
untrusted user's ID. For hosted environments, configure it only through the
provider's trusted secret/configuration settings.

For Vite hot reload, create the project-root `.env.local` (not
`frontend/.env.local`) and set `VITE_SUPABASE_URL`,
`VITE_SUPABASE_PUBLISHABLE_KEY`, and `VITE_API_BASE_URL`. Compose builds take
these `VITE_` values from the project-root `.env`. The publishable key is public
and compiled into the static frontend; a legacy anon key is supported
temporarily. Never use a secret or service-role key in the browser. Review the
database target before starting the API or applying an Alembic migration. The
database volume persists local data. Do not use this Compose configuration or
fallback credentials in production.

## Production deployment preparation (not deployed)

- The API rejects production startup unless the Supabase URL and CORS origins
  use HTTPS, trusted hosts are explicit, and the PostgreSQL URL uses a remote
  host with TLS. Production also requires TLS-enabled shared Redis and a
  `RATE_LIMIT_KEY_SECRET` with at least 32 characters. Set `APP_ENV=production`,
  `SUPABASE_URL`, `CORS_ORIGINS`, `TRUSTED_HOSTS`, `DATABASE_URL`, `REDIS_URL`,
  and `RATE_LIMIT_KEY_SECRET` in Render's secret/config store. Do not copy
  development values into production.
- API responses include baseline browser security headers; HSTS is added when
  `APP_ENV=production`. FastAPI fails closed with HTTP 503 for rate-limited
  requests if Redis is unavailable. Redis keys contain only HMAC digests of
  bearer-token fingerprints or client addresses, not raw tokens or addresses.
- The frontend production build rejects missing, HTTP, localhost, or credential-
  bearing `VITE_API_BASE_URL` values. Supabase Realtime is scoped to the signed-
  in user's notifications by a database RLS policy; no ballot or vote-choice
  events are published.
- `render.yaml` and `frontend/vercel.json` are deployment templates only. They
  have not been applied to hosting providers. Do not deploy publicly without
  explicit approval, production configuration, staging smoke tests, and an
  independent security review.

### Deploy the frontend to Vercel

1. Import the GitHub repository as a Vercel project and set **Root Directory**
   to `frontend`. Keep the detected Vite framework, `npm run build`, and `dist`
   output directory; `frontend/vercel.json` also configures the SPA fallback
   and browser security headers.
2. Set production and preview environment variables in Vercel:
   `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`,
   `VITE_SUPABASE_URL=https://<your-project>.supabase.co`, and
   `VITE_SUPABASE_PUBLISHABLE_KEY=<publishable-key>`. A legacy anon key is
   supported temporarily, but never use a Supabase secret or service-role key.
3. Configure Supabase Authentication's Site URL and redirect allowlist to the
   exact Vercel production/preview origins. Enable email signup and choose the
   email-confirmation behavior in the Supabase Dashboard.

### Deploy the API to Render

1. Create a Render Blueprint from the repository using `render.yaml`; do not
   enable automatic deploys until staging verification is complete. The API
   image honors Render's `$PORT`, uses Uvicorn's graceful shutdown, and checks
   `/ready` for health.
2. Provision a managed Redis-compatible service that offers a `rediss://`
   endpoint. Store its URL and a separately generated 32+-character
   `RATE_LIMIT_KEY_SECRET` as Render secrets. Registration and login are
   performed directly against Supabase Auth, so configure Supabase's own Auth
   rate limits and abuse protections in its Dashboard.
3. Set `DATABASE_URL` to the intended Supabase PostgreSQL Session Pooler URL
   with TLS, `SUPABASE_URL`, `CORS_ORIGINS` to the exact HTTPS Vercel origins,
   and `TRUSTED_HOSTS` to the exact Render API hostname. The backend derives
   the Supabase issuer and JWKS URL from `SUPABASE_URL`; set
   `SUPABASE_AUDIENCE=authenticated`. Set `PLATFORM_ADMIN_USER_ID` only through
   trusted operator provisioning if platform-admin organization creation is
   needed.
4. Confirm Render's `/ready` check is green. It verifies PostgreSQL and Redis;
   `/health` is liveness-only. Logs are emitted as JSON with request IDs and do
   not include request bodies or authorization headers.
5. **Optional AI Election Assistant:** Set `AI_ASSISTANT_ENABLED=true` (and
   optionally `AI_ADMIN_DRAFTING_ENABLED=true`) plus `AI_API_KEY`, `AI_MODEL`,
   and an HTTPS `AI_PROVIDER_BASE_URL` in Render's environment/secret settings.
   Leave `AI_ASSISTANT_ENABLED=false` to keep the AI endpoints disabled without
   affecting voting or administration. Never place `AI_API_KEY` in Vercel or any
   `VITE_*` variable.

### Supabase schema release and Realtime

The API never runs migrations at startup. On 2026-12-02, the configured
development Supabase database was confirmed to have an empty `public` schema
and migrated through Alembic head `20261202_03`. The notification RLS policy
and Realtime publication membership are present in its catalog; authenticated
isolation and delivery still need a live smoke test. Apply migrations separately
to every other intended environment before use:

1. Select the intended Supabase project and verify its target read-only without
   printing the connection URL. Take/confirm a recoverable backup first.
2. In a reviewed release job or secured operator environment, set
   `DATABASE_URL` to that project's TLS-enabled migration connection and run:

   ```powershell
   Set-Location backend
   alembic current
   alembic heads
   alembic upgrade head
   alembic current
   Set-Location ..
   ```

3. Confirm the final revision is `20261202_03`. The migrations add audit
   immutability, notifications, and—when Supabase Auth roles/functions and the
   Realtime publication exist—recipient-only notification `SELECT` RLS and
   publication membership. They do not reset or recreate existing tables.
4. In the Supabase Dashboard, confirm Realtime is enabled and
   `notifications` is in the `supabase_realtime` publication. Test that an
   authenticated user can receive only their own notification inserts and
   cannot query another user's rows. The migration is conditional for local
   PostgreSQL CI; this does not prove its Supabase-specific branch works in a
   live project.

Do not use a production downgrade as rollback. Review forward-fix options and
the migration diff before any release; these migration steps are instructions,
not an authorization to run them.

### Database permissions, backups, and monitoring

- Use separate staging and production Supabase projects. Use a migration owner
  only for reviewed releases and a separate, least-privilege runtime database
  role. SQLAlchemy connects directly to PostgreSQL and does not inherit
  PostgREST RLS. The application currently enforces the API access controls;
  only browser Realtime notification reads use the new Supabase `auth.uid()`
  RLS policy.
- Configure Supabase automated backups and point-in-time recovery according to
  the plan's capabilities and retention needs. Before real elections, rehearse
  restoration into a separate isolated project: restore, verify Alembic
  revision and row counts, verify ballot/participation consistency, run
  read-only application smoke checks, and record the recovery time. Do not
  restore over the active project during a rehearsal.
- Recovery objectives, retention, key recovery, and election evidence policy
  remain undecided. No backup restoration or production incident-recovery
  exercise has been performed.
- Render JSON logs and request IDs are available as monitoring integration
  points. External error tracking, metrics, alerts, and incident-response
  automation are not configured.
- The GitHub Actions workflow runs backend lint/tests (including PostgreSQL
  migration/concurrency tests against its dedicated PostgreSQL service) and
  frontend test/lint/build. It does not deploy. Frontend CI uses the reserved
  `.invalid` API hostname only to prove a production build; it is not a real
  service URL.

## Reviewed migration procedure

The API does not apply schema changes on startup. For a release, point
`DATABASE_URL` only at the intended environment, review the target without
printing credentials, and use the backend virtual environment:

```powershell
Set-Location backend
alembic current
alembic heads
alembic upgrade head
alembic current
Set-Location ..
```

Run migration upgrade and downgrade checks only against the isolated PostgreSQL
test database in CI or a disposable local `*_test` database. Never use a
downgrade as a production rollback plan. Revision `20261202_01` adds append-only enforcement for `audit_events`,
`20261202_02` creates the notifications table, and `20261202_03` conditionally
configures recipient-only Supabase Realtime reads. None has been applied to
Supabase. Review and schedule them as a schema release before relying on those
features.

## Recovery

Backups, retention, recovery point/time objectives, key recovery, and election
evidence restoration policy remain undecided. Define and test them before
production. Restoring election data must preserve ballot/participation
consistency and published result history; never validate recovery against
production by running destructive tests.
