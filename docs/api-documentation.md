# API documentation

FastAPI generates the OpenAPI document at `/openapi.json` and interactive docs at
`/docs`. Operational probes are intentionally unversioned; application routes
use `/api/v1`. All application routes require a Supabase bearer access token.
The verifier and authorization behavior are covered by unit/API tests. The
development Supabase PostgreSQL connection is configured and verified; live
Supabase sign-in/JWKS behavior has not been exercised end to end.

## Operations

| Method and path | Auth | Behavior |
|---|---|---|
| `GET /health` | None | Process liveness only; does not imply database availability. |
| `GET /ready` | None | Executes `SELECT 1`; returns `503` if the database cannot be reached. |

## Application route groups

| Routes | Behavior |
|---|---|
| `/api/v1/users/me` | Read/update the authenticated application profile; list the user's active organizations. |
| `/api/v1/organizations` | List accessible organizations; platform-admin-only creation; organization membership management scoped to org admins. |
| `/api/v1/organizations/{organization_id}/elections` | Create/list elections for an organization. |
| `/api/v1/elections/{election_id}` | Read/update election, schedule, close, cancel, and assign election managers. |
| `/api/v1/elections/{election_id}/access` | Return the authenticated member's election-management and turnout capabilities. |
| `/api/v1/elections/{election_id}/candidates` | Read/manage candidates before the election is frozen. |
| `/api/v1/elections/{election_id}/voters` | Assign or revoke voter eligibility before the election is frozen. |
| `/api/v1/elections/{election_id}/ballot` | Read active candidates for an eligible voter. |
| `/api/v1/elections/{election_id}/votes` | Submit a vote with an `Idempotency-Key` header; returns a nonrevealing receipt. |
| `/api/v1/elections/{election_id}/eligibility` | Return the authenticated voter's eligibility/participation status. |
| `/api/v1/elections/{election_id}/turnout` | Return aggregate turnout to authorized managers/admins/auditors. |
| `/api/v1/elections/{election_id}/results` | Publish only after closure; return a result snapshot only after publication. |
| `/api/v1/elections/{election_id}/audit` | Read paginated election/candidate audit events for authorized roles. |

The complete request/response schemas and error responses are available from the
running OpenAPI document. Authenticated browser workflows cover organization and
election administration, voting, turnout, and published results. CSV import,
reports/exports, and rate limiting are not implemented.
