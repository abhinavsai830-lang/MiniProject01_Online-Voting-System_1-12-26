# API documentation

FastAPI generates the OpenAPI document at `/openapi.json` and interactive docs at
`/docs`. Operational probes are intentionally unversioned; application routes
use `/api/v1`. All application routes require a Supabase bearer access token.
The verifier and authorization behavior are covered by unit/API tests that mock
Supabase behavior and use synthetic signing keys. A real development-account
registration/login flow and backend token verification were previously
exercised; live JWKS key rotation has not been verified. Organization and
membership management have not been exercised against the live development
project.

## Operations

| Method and path | Auth | Behavior |
|---|---|---|
| `GET /health` | None | Process liveness only; does not imply database availability. |
| `GET /ready` | None | Executes `SELECT 1`; returns `503` if the database cannot be reached. |

## Application route groups

| Routes | Behavior |
|---|---|
| `/api/v1/users/me` | Read/update the authenticated application profile; list the user's active organizations. |
| `GET /api/v1/organizations` | List active organizations available to the authenticated user; platform admins can list all. |
| `POST /api/v1/organizations` | Create an organization and initial admin membership; restricted to the configured platform admin. |
| `GET /api/v1/organizations/{organization_id}` | Read organization details for active members. |
| `PATCH /api/v1/organizations/{organization_id}` | Edit organization name/time zone; org-admin only. |
| `GET /api/v1/organizations/{organization_id}/members` | List active membership records (including profile email and display name) for org admins, election managers, and auditors. |
| `POST /api/v1/organizations/{organization_id}/members` | Add or reactivate a member by `user_id` or `email` with a server-validated organization role; org-admin only. |
| `PATCH /api/v1/organizations/{organization_id}/members/{user_id}` | Change an active member's role; org-admin only. The last org admin cannot be demoted. |
| `DELETE /api/v1/organizations/{organization_id}/members/{user_id}` | Soft-deactivate a member; org-admin only. The last org admin cannot be removed. |
| `/api/v1/organizations/{organization_id}/elections` | Create/list elections for an organization. |
| `/api/v1/elections/{election_id}` | Read, update, delete (`draft` only, org-admin), schedule, close, cancel, and assign election managers. |
| `/api/v1/elections/{election_id}/access` | Return the authenticated member's election-management and turnout capabilities. |
| `/api/v1/elections/{election_id}/candidates` | Read, add, edit, or delete candidates before the election is frozen; inactive candidates are manager-only. |
| `/api/v1/elections/{election_id}/voters` | List eligible voters (admin/manager/auditor) and assign or revoke voter eligibility before the election is frozen. |
| `POST /api/v1/elections/{election_id}/voters/import/preview` | Validate a UTF-8 CSV upload without changing eligibility; election manager/admin only, maximum 1 MiB and 5,000 rows. |
| `POST /api/v1/elections/{election_id}/voters/import` | Atomically assign/reactivate every valid row after revalidation; rejects the whole import if any row is invalid. CSV contains one `email` column and matches existing active voter profiles. |
| `/api/v1/elections/{election_id}/ballot` | Read active candidates for an eligible voter. |
| `/api/v1/elections/{election_id}/votes` | Submit a vote with an `Idempotency-Key` header; returns a nonrevealing receipt. |
| `/api/v1/elections/{election_id}/eligibility` | Return the authenticated voter's eligibility/participation status. |
| `/api/v1/elections/{election_id}/turnout` | Return aggregate turnout to authorized managers/admins/auditors. |
| `/api/v1/elections/{election_id}/results` | Publish only after closure; return a result snapshot only after publication. |
| `/api/v1/elections/{election_id}/audit` | Read paginated election/candidate audit events for authorized roles. |
| `GET /api/v1/organizations/{organization_id}/audit` | Read organization-scoped audit history for organization administrators and auditors; supports UTC date range, action type, actor, election, limit, and offset filters. |
| `GET /api/v1/users/me/notifications` | List only the caller's persistent in-app notifications, with unread filter and pagination. |
| `POST /api/v1/users/me/notifications/{notification_id}/read` | Mark only the caller's notification as read. |
| `GET /api/v1/ai/status` | Return feature-flag availability for the optional AI Election Assistant (`AI_ASSISTANT_ENABLED`). |
| `POST /api/v1/ai/assistant` | Read-only, grounded voter Q&A backed by approved election/candidate/policy sources; rate-limited and gated by `AI_ASSISTANT_ENABLED`. |
| `POST /api/v1/ai/admin/draft` | Draft-only administrative communication preview for authorized admins/managers (`AI_ADMIN_DRAFTING_ENABLED`); never auto-publishes or sends notifications. |

Authenticated browser clients may also subscribe to Supabase Postgres Changes
for `public.notifications`, filtered by their own `recipient_id`. This requires
migration `20261202_03`, applied to the development database, which grants only
`SELECT` to Supabase's `authenticated` role and applies
`recipient_id = auth.uid()` RLS. Runtime isolation and delivery still need a
live smoke test. The API remains the only path for changing read state. No
ballots, choices, voter-linked vote events, or unpublished results are published
through Realtime. If the subscription is unavailable, the UI falls back to
periodic API refresh.

The complete request/response schemas and error responses are available from the
running OpenAPI document. The authenticated browser workspace supports
organization/member management, election administration, voting, turnout,
published results, and organization-wide audit history. Audit history has
server-enforced organization scope and metadata redaction; the append-only
PostgreSQL trigger requires migration `20261202_01` before that database
protection is active. Notification endpoints require migration
`20261202_02`, and browser Realtime additionally requires `20261202_03`; none
has been applied to the development database. Redis-backed limits apply to
voting, CSV imports, and administrative mutations in production. Supabase Auth
registration/login rate limits must be configured in the Supabase Dashboard.
Email delivery and reports/exports are not implemented.

Scheduled-election state and its audit event are synchronized lazily when
relevant API endpoints access the election; no background scheduler guarantees
a database transition at the exact scheduled second. Ballot submission checks
the configured UTC start and end instants directly. Configuration mutations
lock and refresh the election row, then check its state and start time while
holding that lock through commit or rollback.
