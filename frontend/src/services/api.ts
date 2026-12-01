import axios from 'axios'

export type OrganizationRole = 'org_admin' | 'election_manager' | 'auditor' | 'voter'
export type ElectionStatus =
  | 'draft'
  | 'scheduled'
  | 'active'
  | 'closed'
  | 'results_published'
  | 'cancelled'

export interface HealthResponse {
  status: 'ok'
  service: string
}

export interface Profile {
  id: string
  email: string | null
  display_name: string | null
  is_active: boolean
  is_platform_admin: boolean
}

export interface Organization {
  id: string
  name: string
  timezone: string
  is_active: boolean
  role: OrganizationRole
}

export interface Election {
  id: string
  organization_id: string
  title: string
  description: string | null
  instructions: string | null
  timezone: string
  starts_at: string
  ends_at: string
  status: ElectionStatus
}

export interface ElectionAccess {
  can_manage: boolean
  can_view_turnout: boolean
}

export interface Candidate {
  id: string
  election_id: string
  name: string
  biography: string | null
  affiliation: string | null
  is_active: boolean
}

export interface Eligibility {
  election_id: string
  eligible: boolean
  has_participated: boolean
}

export interface VoteReceipt {
  accepted: boolean
  receipt_id: string
}

export interface Turnout {
  election_id: string
  eligible_voters: number
  participants: number
  percentage: number
}

export interface ResultSnapshot {
  election_id: string
  version: number
  published_at: string
  candidate_totals: Array<{
    candidate_id: string
    candidate_name: string
    votes: number
  }>
  valid_ballots: number
  eligible_voters: number
  turnout_percentage: number
  tied_candidate_ids: string[]
}

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000',
  timeout: 10_000,
  headers: { Accept: 'application/json' },
})

let accessToken: string | null = null

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  return config
})

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function getApiErrorMessage(error: unknown): string {
  if (axios.isAxiosError<{ detail?: string | Array<{ msg?: string }> }>(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      const messages = detail.map((item) => item.msg).filter(Boolean)
      if (messages.length > 0) return messages.join('; ')
    }
    return error.message
  }
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>('/health')
  return data
}

export async function getProfile(): Promise<Profile> {
  const { data } = await api.get<Profile>('/api/v1/users/me')
  return data
}

export async function getMyOrganizations(): Promise<Organization[]> {
  const { data } = await api.get<Organization[]>('/api/v1/users/me/organizations')
  return data
}

export async function createOrganization(payload: { name: string; timezone: string }) {
  const { data } = await api.post<Organization>('/api/v1/organizations', payload)
  return data
}

export async function createElection(
  organizationId: string,
  payload: {
    title: string
    description: string | null
    instructions: string | null
    timezone: string
    starts_at: string
    ends_at: string
  },
) {
  const { data } = await api.post<Election>(
    `/api/v1/organizations/${organizationId}/elections`,
    payload,
  )
  return data
}

export async function getElections(organizationId: string): Promise<Election[]> {
  const { data } = await api.get<Election[]>(
    `/api/v1/organizations/${organizationId}/elections`,
  )
  return data
}

export async function getElectionAccess(electionId: string): Promise<ElectionAccess> {
  const { data } = await api.get<ElectionAccess>(`/api/v1/elections/${electionId}/access`)
  return data
}

export async function addCandidate(electionId: string, name: string) {
  const { data } = await api.post<Candidate>(`/api/v1/elections/${electionId}/candidates`, {
    name,
  })
  return data
}

export async function getCandidates(electionId: string): Promise<Candidate[]> {
  const { data } = await api.get<Candidate[]>(`/api/v1/elections/${electionId}/candidates`)
  return data
}

export async function addOrganizationMember(
  organizationId: string,
  payload: { user_id: string; role: OrganizationRole },
) {
  const { data } = await api.post(
    `/api/v1/organizations/${organizationId}/members`,
    payload,
  )
  return data
}

export async function assignElectionManager(electionId: string, userId: string) {
  await api.post(`/api/v1/elections/${electionId}/managers/${userId}`)
}

export async function assignVoter(electionId: string, userId: string) {
  await api.post(`/api/v1/elections/${electionId}/voters/${userId}`)
}

export async function getEligibility(electionId: string): Promise<Eligibility> {
  const { data } = await api.get<Eligibility>(
    `/api/v1/elections/${electionId}/eligibility`,
  )
  return data
}

export async function getBallot(electionId: string): Promise<Candidate[]> {
  const { data } = await api.get<Candidate[]>(`/api/v1/elections/${electionId}/ballot`)
  return data
}

export async function castVote(electionId: string, candidateId: string, key: string) {
  const { data } = await api.post<VoteReceipt>(
    `/api/v1/elections/${electionId}/votes`,
    { candidate_id: candidateId },
    { headers: { 'Idempotency-Key': key } },
  )
  return data
}

export async function updateElectionStatus(
  electionId: string,
  action: 'schedule' | 'close' | 'publish',
) {
  if (action === 'publish') {
    const { data } = await api.post<ResultSnapshot>(
      `/api/v1/elections/${electionId}/results`,
    )
    return data
  }
  const { data } = await api.post<Election>(
    `/api/v1/elections/${electionId}/${action}`,
  )
  return data
}

export async function getTurnout(electionId: string): Promise<Turnout> {
  const { data } = await api.get<Turnout>(`/api/v1/elections/${electionId}/turnout`)
  return data
}

export async function getResults(electionId: string): Promise<ResultSnapshot> {
  const { data } = await api.get<ResultSnapshot>(
    `/api/v1/elections/${electionId}/results`,
  )
  return data
}
