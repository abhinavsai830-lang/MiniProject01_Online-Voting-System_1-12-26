# Database design and implementation status

The SQLAlchemy models and Alembic revisions define the current domain schema.
All revisions through Alembic head `20261202_03` have been applied to the
verified development Supabase database after a read-only empty-schema preflight.
The notification RLS policy and Realtime publication membership are present in
the database catalog; authenticated isolation and delivery still need a live
smoke test. All IDs are UUIDs; application timestamps are UTC; election and
organization time zones use IANA names.

## Implemented tables

| Entity | Relationships and constraints |
|---|---|
| `organizations` | Tenant root; owns memberships and elections. |
| `profiles` | Application profile only; `id` mirrors a verified Supabase subject UUID. There is deliberately no FK to Supabase's separately managed `auth.users` table. |
| `organization_memberships` | FKs to organization and profile; unique `(organization_id, user_id)`; constrained server-side role and active status. |
| `elections` | FK to organization and creator profile; lifecycle, schedule, timezone, and indexes by organization/status/start. |
| `election_managers` | Election assignment for users with an active election-manager organization role. |
| `candidates` | FK to election; composite uniqueness supports an election-scoped ballot FK. |
| `election_voters` | FKs to election and voter profile; unique `(election_id, voter_id)`; eligibility flag. |
| `voter_participation` | FK to election and voter; unique `(election_id, voter_id)`; stores participation, not candidate selection. |
| `ballots` | FK to election and candidate; no voter ID or participation FK; unique candidate/election relationship. |
| `idempotency_records` | Scoped SHA-256 digest of the supplied idempotency key and a receipt reference; no request payload or candidate choice is stored. |
| `election_results` | FK to election; versioned JSON snapshot, unique `(election_id, version)`. |
| `audit_events` | Optional organization/actor; event metadata excludes ballot choice. Revision `20261202_01` adds a history index and PostgreSQL triggers rejecting row updates, deletes, and truncation; applied to the development database. |
| `notifications` | Recipient-scoped persistent in-app notice with organization/election context, event type, creation time, and nullable read time; added by revision `20261202_02`. Revision `20261202_03` conditionally enables Supabase Auth RLS and adds the table to `supabase_realtime` when the Supabase auth function, role, and publication exist; applied to development, with runtime isolation/delivery smoke tests outstanding. |

Direct SQLAlchemy connections do not inherit Supabase Auth RLS. API access to
notifications remains recipient-scoped in FastAPI; the RLS policy is for
browser Realtime reads authenticated as the notification recipient.

AI-document and security-event tables are not implemented.
CSV imports use existing profiles and `election_voters`; they do not create
accounts or persist uploaded files.

## Ballot storage boundary

The vote service writes `voter_participation` and `ballots` in one transaction.
Participation has a unique voter/election constraint; a ballot row has no voter
identity. A retry with an existing user/election/idempotency-key digest returns
the original nonrevealing receipt without comparing or storing the new candidate
payload.

This is data minimization and **not strong anonymity**. Timing, transaction
ordering, application/database logs, backups, privileged access, and small
election populations may permit correlation. No blind-signature,
anonymous-credential, encryption, or zero-knowledge protocol is implemented.

## Constraints and operational gaps

- Foreign keys use restrictive deletion for election evidence.
- Eligibility, participation, election-manager assignments, and result versions
  have database uniqueness constraints.
- Ballot candidate/election membership is enforced with a composite foreign key.
- The application checks roles and organization/election scope. PostgreSQL
  grants, row-level security, and a separate tally-access role are not configured.
- The audit API exposes organization-scoped history only to organization
  administrators and auditors. The append-only trigger prevents ordinary
  `UPDATE` and `DELETE` statements, but a database owner/superuser can disable
  triggers; export/backup integrity and privileged-access controls remain
  operational responsibilities.
- The initial migration was applied after confirming the development schema had
  no application tables or migration history. All revisions through
  `20261202_03` are now applied there. PostgreSQL upgrade/downgrade and
  concurrent-vote cases are covered by the isolated CI database; load testing
  remains outstanding.
- The audit-immutability revision is applied to development and covered by the
  isolated PostgreSQL migration test; production rollout remains a separate
  reviewed release step.
- `profiles.id` has no cross-schema FK to Supabase `auth.users`; account lifecycle
  cleanup must be handled through a reviewed application process.
- Retention and deletion rules require jurisdictional and organizational review
  before real data is stored.

## Migration policy

Use Alembic migrations for every schema change. Review upgrade and downgrade
behavior and test against an isolated database. Production schema changes must
use reviewed migrations; do not edit managed production tables manually. A
non-reversible migration needs a documented backup/restore procedure and
explicit release approval.
