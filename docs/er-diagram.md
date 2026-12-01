# Entity relationship diagram

The following entities match the initial application schema. The migration still
requires PostgreSQL validation. `PROFILES.id` mirrors a Supabase subject UUID but
has no FK to Supabase's managed `auth.users` table.

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERSHIPS : has
    PROFILES ||--o{ ORGANIZATION_MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ ELECTIONS : owns
    ELECTIONS ||--o{ ELECTION_MANAGERS : assigns
    PROFILES ||--o{ ELECTION_MANAGERS : manages
    ELECTIONS ||--o{ CANDIDATES : contains
    ELECTIONS ||--o{ ELECTION_VOTERS : freezes
    PROFILES ||--o{ ELECTION_VOTERS : eligible
    ELECTIONS ||--o{ VOTER_PARTICIPATION : records
    PROFILES ||--o{ VOTER_PARTICIPATION : participates
    ELECTIONS ||--o{ BALLOTS : receives
    CANDIDATES ||--o{ BALLOTS : selected_by
    ELECTIONS ||--o{ ELECTION_RESULTS : publishes
    ORGANIZATIONS ||--o{ AUDIT_EVENTS : records
    PROFILES ||--o{ AUDIT_EVENTS : acts
    ELECTIONS ||--o{ IDEMPOTENCY_RECORDS : scopes
```

`BALLOTS` has no relationship to `PROFILES` or `VOTER_PARTICIPATION`. The candidate-to-ballot relationship is required for tallying. This separation reduces direct identity linkage but does not prevent timing or privileged-access correlation; see [database design](database-design.md) and [threat model](threat-model.md).
