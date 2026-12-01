# Security model and checklist

## Security boundary

The backend is authoritative for identity, authorization, election state,
eligibility, ballot acceptance, tallying, and publication. A hidden frontend
button is not a security control. Supabase JWT verification and application
authorization are implemented. Development PostgreSQL connectivity and the
initial schema migration are verified; end-to-end Supabase sign-in/JWKS behavior
is not. PostgreSQL least-privilege roles and RLS are not configured or relied
upon by SQLAlchemy.

## Role and scope matrix

| Capability | Platform admin | Org admin | Assigned election manager | Voter | Auditor |
|---|---:|---:|---:|---:|---:|
| Create organizations | Configured subject only | No | No | No | No |
| Manage organization members | No by default | Own org | No | No | Read-only directory |
| Configure assigned election before opening | No by default | Own org | Assigned election | No | Read-only |
| Cast ballot | No | No | No | Own eligible election | No |
| View turnout | No by default | Own org | Assigned election | No | Own org |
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
- [ ] Configure and exercise a real Supabase project, including key rotation and
  account/session lifecycle.
- [ ] Validate PostgreSQL constraints, transaction behavior, migrations, and
  simultaneous ballot submissions against PostgreSQL.
- [ ] Configure least-privilege database roles and decide whether tested RLS or
  application-only authorization is the operational policy.
- [x] Restrict local CORS origins, HTTP methods, and headers; production origins
  still need explicit deployment configuration.
- [ ] Add request-size controls, upload validation, rate limiting, and abuse
  monitoring.
- [x] Avoid logging request bodies, authorization headers, or ballot choices in
  the current request logger.
- [x] Verify TLS connectivity to the development PostgreSQL pooler and apply the
  initial Alembic schema after a read-only empty-schema preflight.
- [x] Run PostgreSQL concurrency and migration integration cases in CI against
  its isolated test database.
- [ ] Configure managed secrets, backup/recovery, alerts, and an incident plan.
- [x] Keep candidate choice out of voter-linked participation/audit records and
  vote receipts; tests assert the receipt does not reveal the choice.
- [x] Gate result retrieval until publication and require election closure before
  publishing.
- [ ] Perform independent security review before real elections.

Checked items describe repository code and tests, not external configuration or
certification. This checklist is not evidence that the system is safe for real
elections.
