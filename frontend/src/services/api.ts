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

export interface OrganizationDetails {
  id: string
  name: string
  timezone: string
  is_active: boolean
}

export interface OrganizationMembership {
  id: string
  organization_id: string
  user_id: string
  role: OrganizationRole
  is_active: boolean
  email?: string | null
  display_name?: string | null
}

export interface ElectionVoter {
  voter_id: string
  email: string | null
  display_name: string | null
  is_eligible: boolean
}

export interface AuditEvent {
  id: string
  actor_id: string | null
  event_type: string
  resource_type: string
  resource_id: string | null
  created_at: string
  metadata: Record<string, unknown>
}

export interface AuditEventPage {
  items: AuditEvent[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}

export interface AuditFilters {
  start_at?: string
  end_at?: string
  event_type?: string
  actor_id?: string
  election_id?: string
}

export interface VoterImportRow {
  row_number: number
  email: string | null
  status: 'ready' | 'already_assigned' | 'invalid'
  message: string | null
}

export interface VoterImportPreview {
  rows: VoterImportRow[]
  ready_count: number
  already_assigned_count: number
  invalid_count: number
}

export interface VoterImportResult {
  imported_count: number
  reactivated_count: number
  already_assigned_count: number
}

export interface UserNotification {
  id: string
  organization_id: string
  election_id: string
  event_type: string
  title: string
  body: string
  created_at: string
  read_at: string | null
}

export interface NotificationPage {
  items: UserNotification[]
  total: number
  unread_count: number
  limit: number
  offset: number
  has_more: boolean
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

export interface ElectionUpdatePayload {
  title: string
  description: string | null
  instructions: string | null
  timezone: string
  starts_at: string
  ends_at: string
}

export interface CandidateUpdatePayload {
  name: string
  biography: string | null
  affiliation: string | null
  is_active: boolean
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

export interface AiSourceReference {
  title: string
  kind: 'election' | 'candidates' | 'results' | 'policy' | 'faq'
  reference: string
}

export interface AiHistoryTurn {
  role: 'user' | 'assistant'
  content: string
}

export interface AiAssistantResponse {
  answer: string
  sources: AiSourceReference[]
  grounded: boolean
  fallback_used: boolean
  refused_reason?: string | null
}

export type AiDraftType =
  | 'announcement'
  | 'voter_notification'
  | 'faq'
  | 'policy_summary'
  | 'candidate_summary'

export interface AiAdminDraftResponse {
  draft_type: AiDraftType
  title: string
  content: string
  sources: AiSourceReference[]
  requires_admin_review: true
  fallback_used: boolean
}

export interface AiStatusResponse {
  enabled: boolean
  admin_drafting_enabled: boolean
  provider_configured: boolean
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
  if (axios.isAxiosError<{
    detail?: string | Array<{ msg?: string }> | { message?: string }
  }>(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (detail && !Array.isArray(detail) && typeof detail.message === 'string') {
      return detail.message
    }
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

export async function updateProfile(displayName: string | null): Promise<Profile> {
  const { data } = await api.patch<Profile>('/api/v1/users/me', {
    display_name: displayName,
  })
  return data
}

export async function getMyNotifications(
  limit = 10,
  offset = 0,
): Promise<NotificationPage> {
  const { data } = await api.get<NotificationPage>('/api/v1/users/me/notifications', {
    params: { limit, offset },
  })
  return data
}

export async function markNotificationRead(notificationId: string): Promise<UserNotification> {
  const { data } = await api.post<UserNotification>(
    `/api/v1/users/me/notifications/${notificationId}/read`,
  )
  return data
}

export async function getMyOrganizations(): Promise<Organization[]> {
  const { data } = await api.get<Organization[]>('/api/v1/users/me/organizations')
  return data
}

export async function createOrganization(
  payload: { name: string; timezone: string },
): Promise<OrganizationDetails> {
  const { data } = await api.post<OrganizationDetails>('/api/v1/organizations', payload)
  return data
}

export async function updateOrganization(
  organizationId: string,
  payload: { name: string; timezone: string },
): Promise<OrganizationDetails> {
  const { data } = await api.patch<OrganizationDetails>(
    `/api/v1/organizations/${organizationId}`,
    payload,
  )
  return data
}

export async function getOrganizationMembers(
  organizationId: string,
): Promise<OrganizationMembership[]> {
  const { data } = await api.get<OrganizationMembership[]>(
    `/api/v1/organizations/${organizationId}/members`,
  )
  return data
}

export async function getOrganizationAudit(
  organizationId: string,
  filters: AuditFilters & { limit: number; offset: number },
): Promise<AuditEventPage> {
  const { data } = await api.get<AuditEventPage>(
    `/api/v1/organizations/${organizationId}/audit`,
    { params: filters },
  )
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

export async function updateElection(
  electionId: string,
  payload: Partial<ElectionUpdatePayload>,
): Promise<Election> {
  const { data } = await api.patch<Election>(`/api/v1/elections/${electionId}`, payload)
  return data
}

export async function deleteElection(electionId: string): Promise<void> {
  await api.delete(`/api/v1/elections/${electionId}`)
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

export async function addCandidate(
  electionId: string,
  name: string,
  details?: { affiliation?: string | null; biography?: string | null },
) {
  const { data } = await api.post<Candidate>(`/api/v1/elections/${electionId}/candidates`, {
    name,
    ...(details?.affiliation ? { affiliation: details.affiliation } : {}),
    ...(details?.biography ? { biography: details.biography } : {}),
  })
  return data
}

export async function getCandidates(
  electionId: string,
  includeInactive = false,
): Promise<Candidate[]> {
  const { data } = await api.get<Candidate[]>(`/api/v1/elections/${electionId}/candidates`, {
    params: includeInactive ? { include_inactive: true } : undefined,
  })
  return data
}

export async function updateCandidate(
  electionId: string,
  candidateId: string,
  payload: CandidateUpdatePayload,
): Promise<Candidate> {
  const { data } = await api.patch<Candidate>(
    `/api/v1/elections/${electionId}/candidates/${candidateId}`,
    payload,
  )
  return data
}

export async function deleteCandidate(electionId: string, candidateId: string): Promise<void> {
  await api.delete(`/api/v1/elections/${electionId}/candidates/${candidateId}`)
}

export async function addOrganizationMember(
  organizationId: string,
  payload: { user_id?: string; email?: string; role: OrganizationRole },
): Promise<OrganizationMembership> {
  const { data } = await api.post<OrganizationMembership>(
    `/api/v1/organizations/${organizationId}/members`,
    payload,
  )
  return data
}

export async function updateOrganizationMemberRole(
  organizationId: string,
  userId: string,
  role: OrganizationRole,
): Promise<OrganizationMembership> {
  const { data } = await api.patch<OrganizationMembership>(
    `/api/v1/organizations/${organizationId}/members/${userId}`,
    { role },
  )
  return data
}

export async function removeOrganizationMember(
  organizationId: string,
  userId: string,
): Promise<void> {
  await api.delete(`/api/v1/organizations/${organizationId}/members/${userId}`)
}

export async function assignElectionManager(electionId: string, userId: string) {
  await api.post(`/api/v1/elections/${electionId}/managers/${userId}`)
}

export async function getElectionVoters(electionId: string): Promise<ElectionVoter[]> {
  const { data } = await api.get<ElectionVoter[]>(`/api/v1/elections/${electionId}/voters`)
  return data
}

export async function assignVoter(electionId: string, userId: string) {
  await api.post(`/api/v1/elections/${electionId}/voters/${userId}`)
}

export async function removeVoter(electionId: string, userId: string) {
  await api.delete(`/api/v1/elections/${electionId}/voters/${userId}`)
}

async function postVoterCsv<T>(electionId: string, action: 'preview' | 'import', file: File) {
  if (file.size > 1_048_576) throw new Error('CSV exceeds the 1 MiB upload limit.')
  const contents = await file.text()
  const { data } = await api.post<T>(
    `/api/v1/elections/${electionId}/voters/import${action === 'preview' ? '/preview' : ''}`,
    contents,
    { headers: { 'Content-Type': 'text/csv' } },
  )
  return data
}

export function previewVoterCsv(electionId: string, file: File): Promise<VoterImportPreview> {
  return postVoterCsv<VoterImportPreview>(electionId, 'preview', file)
}

export function importVoterCsv(electionId: string, file: File): Promise<VoterImportResult> {
  return postVoterCsv<VoterImportResult>(electionId, 'import', file)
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
  action: 'schedule' | 'close' | 'cancel' | 'publish',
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

export async function getAiStatus(): Promise<AiStatusResponse> {
  const { data } = await api.get<AiStatusResponse>('/api/v1/ai/status')
  return data
}

export async function askAiAssistant(payload: {
  question: string
  organization_id?: string
  election_id?: string
  history?: AiHistoryTurn[]
}): Promise<AiAssistantResponse> {
  const { data } = await api.post<AiAssistantResponse>('/api/v1/ai/assistant', payload)
  return data
}

export async function generateAdminAiDraft(payload: {
  election_id: string
  draft_type: AiDraftType
  notes?: string
}): Promise<AiAdminDraftResponse> {
  const { data } = await api.post<AiAdminDraftResponse>('/api/v1/ai/admin/draft', payload)
  return data
}
