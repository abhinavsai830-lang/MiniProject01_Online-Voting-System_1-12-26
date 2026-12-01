# Database design and implementation status

The SQLAlchemy models and initial Alembic revision define the current domain
schema. The initial migration has been applied to the verified development
Supabase database, and Alembic reports no schema drift. All IDs are UUIDs;
application timestamps are UTC; election and organization time zones use IANA
names.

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
| `audit_events` | Optional organization/actor; event metadata excludes ballot choice. Append-only behavior is not yet enforced by database grants. |

Notification, AI-document, and security-event tables are not implemented.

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
- The initial migration was applied after confirming the development schema had
  no application tables or migration history. PostgreSQL upgrade/downgrade and
  concurrent-vote cases are covered by the isolated CI database; load testing
  remains outstanding.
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
