# Threat model

## Scope and assumptions

The repository implements a preliminary institutional-election backend:
Supabase JWKS JWT verification, application-level roles, election lifecycle and
eligibility checks, transactional ballot acceptance, and gated result
publication. The frontend remains a public landing page. Supabase and production
PostgreSQL are not configured, PostgreSQL-specific tests have not run, and there
has been no independent security review. Risk remains high.

| Threat | Current mitigation | Residual risk |
|---|---|---|
| Malicious voter | Server-side eligibility/state checks and unique participation constraint. | PostgreSQL concurrency behavior is unverified; account sharing, coercion, device compromise, and denial of service remain. |
| Compromised voter account | Signature/issuer/audience/expiry validation and provider-managed identity. | A compromised valid account may vote before detection; no recovery process or live provider configuration exists. |
| Malicious administrator | Organization/election-scoped roles and minimized audit events. | No two-person approval or database-level immutable audit policy; administrators may manipulate configuration or collude. |
| Insider correlation | Separate participation and ballot rows; no voter ID in ballot or vote receipt. | Timestamps, transaction order, logs, backups, small electorates, and privileged access may permit correlation. This is not cryptographic anonymity. |
| Concurrent submissions | One transaction, unique participation constraint, and idempotency. | Tests use SQLite; target PostgreSQL row-locking and race behavior remain unverified. |
| Database compromise | Restrictive FKs and application checks. | Least-privilege grants, RLS policy, and a distinct tally role are not configured; privileged attackers may read/alter evidence. |
| API abuse / IDOR | Centralized permission helpers and organization/election checks. | Rate limits, request-size controls, and broad HTTP-level IDOR testing are absent. |
| Denial of service | Database health checks and request timeouts in the JWKS client. | No application rate limiting, capacity/load testing, or election-time incident process. |
| Data leakage | Request logger omits request bodies and auth headers; vote receipt omits candidate choice. | Production logs, backups, exports, and infrastructure are not configured or reviewed. |
| Credential compromise | No service-role key is required by the backend verifier. | Secret-manager integration, rotation procedures, and operational controls are not configured. |
| AI prompt injection | No AI capability or election authority is implemented. | Future AI features need an approved-source allowlist and must remain isolated from voting/tallying. |
| Third-party outage | Identity and database are explicit dependencies. | No tested provider outage or recovery procedure; identity/database outages may prevent voting. |
| Coercion / vote buying | Not solved by this web-app architecture. | Remote voting cannot ensure a private environment or prevent coercion. |

## Ballot privacy decision and limitations

The implementation separates voter participation from ballot rows and forbids
voter identifiers in ballot records. This limits routine direct linkage; it is
**not anonymous voting**. Database transaction order, timestamps, logs, backups,
small electorates, and privileged insiders remain correlation paths. The system
must not claim strong anonymity or suitability for public elections. If insider
unlinkability is required, pause implementation and select an established,
independently reviewed voting protocol with specialist review; do not invent
cryptography.

## Release gates

Do not use real ballots until a real identity provider and PostgreSQL are
configured, migrations and concurrent voting tests pass on PostgreSQL, access
controls and recovery are independently exercised, operations are rehearsed,
and independent election-security reviewers have no unresolved critical
findings.
