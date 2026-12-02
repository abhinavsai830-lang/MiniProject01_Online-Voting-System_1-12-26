# Security model and checklist

## Security boundary

The backend is authoritative for identity, authorization, election state,
eligibility, ballot acceptance, tallying, and publication. A hidden frontend
button is not a security control. Supabase JWT verification and application
authorization are implemented. A real development-account registration/login
flow and backend access-token verification were previously exercised.
Automated auth tests mock Supabase and use synthetic signing keys; live JWKS key
rotation remains unverified. Development PostgreSQL connectivity and migrations
through `20261202_03` are verified. The notification recipient RLS policy and
Realtime publication membership are present in the development database, but
authenticated isolation and delivery need a live smoke test. Other API access
is enforced by FastAPI because direct SQLAlchemy connections do not inherit
Supabase/PostgREST RLS. A least-privilege runtime database role is not yet
configured or verified.

## Role and scope matrix

| Capability | Platform admin | Org admin | Assigned election manager | Voter | Auditor |
|---|---:|---:|---:|---:|---:|
| Create organizations | Configured subject only | No | No | No | No |
| Manage organization members | No by default | Own org | No | No | Read-only directory |
| Configure assigned election before opening | No by default | Own org | Assigned election | No | Read-only |
| Cast ballot | No | No | No | Own eligible election | No |
| View turnout | No by default | Own org | Assigned election | No | Own org |
| Read organization audit history | No by default | Own org | No | No | Own org |
| Read/mark notifications | Own only | Own only | Own only | Own only | Own only |
| View unpublished candidate totals | No | No | No | No | No |
| Read published results | Membership required | Membership required | Membership required | Membership required | Membership required |
| Read voter-linked candidate choice | Never | Never | Never | Never | Never |

Every grant is scoped by organization/election. Platform-admin status does not
grant a route for inspecting ballot choices.

## Implementation checklist

- [x] Verify JWT signature, issuer, audience, expiration, UUID subject, and an
  explicit ES256/RS256 allowlist; unit tests cover valid and invalid tokens.
- [x] Store roles server-side and provision platform-level organization creation
  through a configured subject UUID.
- [x] Enforce organization and election scope in services/routes; tests cover
  role denial, an outsider, and unpublished results.
- [x] Exercise development-account registration/login and backend token
  verification against the configured Supabase project (reported from the
  previous development session).
- [ ] Exercise live JWKS key rotation; automated signing-key rotation tests use
  synthetic keys and do not verify provider rotation.
- [ ] Validate PostgreSQL constraints, transaction behavior, migrations, and
  simultaneous ballot and election-configuration races against PostgreSQL.
- [ ] Configure least-privilege database roles and decide whether tested RLS or
  application-only authorization is the operational policy.
- [x] Restrict local CORS origins, HTTP methods, and headers; production origins
  and trusted hosts are required at production startup; set deployment values.
- [x] Validate CSV upload content type, UTF-8 encoding, and a 1 MiB request
  limit; add baseline browser security response headers.
- [x] Add shared Redis rate limiting for voting submissions, CSV imports, and
  election/organization mutations; production fails closed if Redis is down.
- [ ] Configure Supabase Auth provider limits for registration/login and
  platform-level abuse monitoring.
- [x] Avoid logging request bodies, authorization headers, or ballot choices in
  the current request logger.
- [x] Verify TLS connectivity to the development PostgreSQL pooler and apply the
  initial Alembic schema after a read-only empty-schema preflight.
- [x] Run PostgreSQL concurrency and migration integration cases in CI against
  its isolated test database.
- [ ] Run the new election-configuration race cases in CI against its isolated
  PostgreSQL test database.
- [ ] Configure managed secrets, backup/recovery, alerts, and an incident plan.
- [x] Keep candidate choice out of voter-linked participation/audit records and
  vote receipts; tests assert the receipt does not reveal the choice.
- [x] Gate result retrieval until publication and require election closure before
  publishing.
- [x] Serialize election configuration and ballot transactions on the election
  row, checking lifecycle state and UTC start/end instants while holding the
  transaction lock.
- [x] Scope audit reads to organization administrators and auditors, support
  filtering/pagination, redact sensitive metadata keys, and add an isolated-DB
  tested PostgreSQL append-only trigger migration.
- [x] Apply the audit-immutability migration to the development database through
  a reviewed release step.
- [x] Implement recipient-only notification RLS and Realtime publication
  migration; applied to the development database.
- [ ] Verify the new Supabase Realtime policy and subscription against a real
  development account.
- [ ] Perform independent security review before real elections.

Checked items describe repository code and tests, not external configuration or
certification. This checklist is not evidence that the system is safe for real
elections.
