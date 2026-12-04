import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { Session } from '@supabase/supabase-js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Workspace from './Workspace'

const apiMocks = vi.hoisted(() => ({
  addCandidate: vi.fn(),
  addOrganizationMember: vi.fn(),
  assignElectionManager: vi.fn(),
  assignVoter: vi.fn(),
  askAiAssistant: vi.fn(),
  castVote: vi.fn(),
  createElection: vi.fn(),
  createOrganization: vi.fn(),
  deleteCandidate: vi.fn(),
  deleteElection: vi.fn(),
  generateAdminAiDraft: vi.fn(),
  getAiStatus: vi.fn(),
  getBallot: vi.fn(),
  getCandidates: vi.fn(),
  getElections: vi.fn(),
  getElectionAccess: vi.fn(),
  getElectionVoters: vi.fn(),
  getEligibility: vi.fn(),
  getMyNotifications: vi.fn(),
  getMyOrganizations: vi.fn(),
  getOrganizationAudit: vi.fn(),
  getOrganizationMembers: vi.fn(),
  getProfile: vi.fn(),
  getResults: vi.fn(),
  getTurnout: vi.fn(),
  importVoterCsv: vi.fn(),
  markNotificationRead: vi.fn(),
  previewVoterCsv: vi.fn(),
  removeOrganizationMember: vi.fn(),
  removeVoter: vi.fn(),
  setAccessToken: vi.fn(),
  updateOrganization: vi.fn(),
  updateOrganizationMemberRole: vi.fn(),
  updateCandidate: vi.fn(),
  updateElection: vi.fn(),
  updateElectionStatus: vi.fn(),
  updateProfile: vi.fn(),
}))

const authMocks = vi.hoisted(() => ({
  signOut: vi.fn(),
  setRealtimeAuth: vi.fn(),
  channel: vi.fn(),
  subscribe: vi.fn(),
  on: vi.fn(),
  removeChannel: vi.fn(),
}))

vi.mock('../services/api', () => ({
  ...apiMocks,
  getApiErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : 'Something went wrong.',
}))

vi.mock('../services/auth', () => ({
  supabase: {
    auth: { signOut: authMocks.signOut },
    realtime: { setAuth: authMocks.setRealtimeAuth },
    channel: authMocks.channel,
    removeChannel: authMocks.removeChannel,
  },
}))

const electionId = 'c0e1c0de-0000-4000-8000-000000000001'
const candidateId = 'c0e1c0de-0000-4000-8000-000000000002'
const testSession = {
  access_token: 'test-access-token',
  token_type: 'bearer',
  expires_in: 3600,
  expires_at: 1_893_456_000,
  refresh_token: 'test-refresh-token',
  user: {
    id: 'c0e1c0de-0000-4000-8000-000000000003',
    app_metadata: { provider: 'email', providers: ['email'] },
    user_metadata: {},
    aud: 'authenticated',
    created_at: '2026-01-01T00:00:00Z',
    email: 'voter@example.com',
  },
} satisfies Session

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const onSignOut = vi.fn()

  const view = render(
    <QueryClientProvider client={queryClient}>
      <Workspace session={testSession} onSignOut={onSignOut} />
    </QueryClientProvider>,
  )
  return { ...view, onSignOut }
}

async function prepareBallot() {
  await screen.findByRole('heading', { name: 'Your ballot' })
  const candidate = screen.getByRole('radio', { name: 'Candidate A' })
  const confirmation = screen.getByRole('checkbox', {
    name: /i confirm this is my intended selection/i,
  })
  return { candidate, confirmation }
}

afterEach(cleanup)

describe('voter ballot workflow', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    authMocks.signOut.mockResolvedValue({ error: null })
    authMocks.on.mockReturnThis()
    authMocks.subscribe.mockImplementation((callback) => {
      callback('SUBSCRIBED')
      return {}
    })
    authMocks.channel.mockReturnValue({
      on: authMocks.on,
      subscribe: authMocks.subscribe,
    })
    apiMocks.getProfile.mockResolvedValue({
      id: testSession.user.id,
      email: testSession.user.email,
      display_name: null,
      is_active: true,
      is_platform_admin: false,
    })
    apiMocks.getMyOrganizations.mockResolvedValue([
      {
        id: 'c0e1c0de-0000-4000-8000-000000000004',
        name: 'Test organization',
        timezone: 'UTC',
        is_active: true,
        role: 'voter',
      },
    ])
    apiMocks.getOrganizationAudit.mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
      has_more: false,
    })
    apiMocks.getMyNotifications.mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
      limit: 10,
      offset: 0,
      has_more: false,
    })
    apiMocks.markNotificationRead.mockResolvedValue({})
    apiMocks.previewVoterCsv.mockResolvedValue({
      rows: [],
      ready_count: 0,
      already_assigned_count: 0,
      invalid_count: 0,
    })
    apiMocks.importVoterCsv.mockResolvedValue({
      imported_count: 0,
      reactivated_count: 0,
      already_assigned_count: 0,
    })
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: 'c0e1c0de-0000-4000-8000-000000000004',
        title: 'Board election',
        description: null,
        instructions: null,
        timezone: 'UTC',
        starts_at: '2026-12-01T00:00:00Z',
        ends_at: '2026-12-02T00:00:00Z',
        status: 'active',
      },
    ])
    apiMocks.getCandidates.mockResolvedValue([
      {
        id: candidateId,
        election_id: electionId,
        name: 'Candidate A',
        biography: null,
        affiliation: null,
        is_active: true,
      },
    ])
    apiMocks.getElectionAccess.mockResolvedValue({
      can_manage: false,
      can_view_turnout: false,
    })
    apiMocks.getElectionVoters.mockResolvedValue([])
    apiMocks.getEligibility.mockResolvedValue({
      election_id: electionId,
      eligible: true,
      has_participated: false,
    })
    apiMocks.getBallot.mockResolvedValue([
      {
        id: candidateId,
        election_id: electionId,
        name: 'Candidate A',
        biography: null,
        affiliation: null,
        is_active: true,
      },
    ])
    apiMocks.getResults.mockResolvedValue(null)
    apiMocks.getTurnout.mockResolvedValue(null)
    apiMocks.getAiStatus.mockResolvedValue({
      enabled: false,
      admin_drafting_enabled: false,
      provider_configured: false,
    })
  })

  it('explains secure first-admin setup when the account has no organization', async () => {
    apiMocks.getMyOrganizations.mockResolvedValue([])
    renderWorkspace()

    expect(await screen.findByText(/trusted operator setting up this instance/i))
      .toBeInTheDocument()
    expect(screen.getByText(testSession.user.id)).toBeInTheDocument()
    expect(screen.getByText(/does not grant administrator access by itself/i))
      .toBeInTheDocument()
  })

  it('requires a candidate selection and explicit confirmation before submission', async () => {
    renderWorkspace()
    const { candidate, confirmation } = await prepareBallot()
    const submit = screen.getByRole('button', { name: 'Submit ballot' })

    expect(submit).toBeDisabled()
    fireEvent.click(candidate)
    expect(submit).toBeDisabled()
    fireEvent.click(confirmation)
    expect(submit).toBeEnabled()
    expect(apiMocks.castVote).not.toHaveBeenCalled()
  })

  it('retries a failed submission with the same idempotency key', async () => {
    apiMocks.castVote
      .mockRejectedValueOnce(new Error('Temporary network failure'))
      .mockResolvedValue({ accepted: true, receipt_id: 'private-receipt-id' })
    renderWorkspace()
    const { candidate, confirmation } = await prepareBallot()
    fireEvent.click(candidate)
    fireEvent.click(confirmation)
    fireEvent.click(screen.getByRole('button', { name: 'Submit ballot' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Temporary network failure')
    fireEvent.click(await screen.findByRole('button', { name: 'Retry the same submission' }))

    expect(await screen.findByText(/Receipt ID:/)).toHaveTextContent('private-receipt-id')
    expect(apiMocks.castVote).toHaveBeenCalledTimes(2)
    expect(apiMocks.castVote.mock.calls[0][0]).toBe(electionId)
    expect(apiMocks.castVote.mock.calls[0][1]).toBe(candidateId)
    expect(apiMocks.castVote.mock.calls[0][2]).toBe(apiMocks.castVote.mock.calls[1][2])
  })

  it('shows previous participation without loading another ballot', async () => {
    apiMocks.getEligibility.mockResolvedValue({
      election_id: electionId,
      eligible: true,
      has_participated: true,
    })
    renderWorkspace()

    expect(await screen.findByText(/a ballot was accepted for this election/i)).toBeInTheDocument()
    expect(apiMocks.getBallot).not.toHaveBeenCalled()
  })

  it('shows published results to organization members', async () => {
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: 'c0e1c0de-0000-4000-8000-000000000004',
        title: 'Board election',
        description: null,
        instructions: null,
        timezone: 'UTC',
        starts_at: '2026-12-01T00:00:00Z',
        ends_at: '2026-12-02T00:00:00Z',
        status: 'results_published',
      },
    ])
    apiMocks.getResults.mockResolvedValue({
      election_id: electionId,
      version: 1,
      published_at: '2026-12-03T00:00:00Z',
      candidate_totals: [
        { candidate_id: candidateId, candidate_name: 'Candidate A', votes: 42 },
      ],
      valid_ballots: 50,
      eligible_voters: 100,
      turnout_percentage: 50,
      tied_candidate_ids: [],
    })
    renderWorkspace()

    expect(await screen.findByRole('region', { name: 'Published results' })).toBeInTheDocument()
    expect(screen.getByText('42')).toBeInTheDocument()
    expect(screen.getByText('50% turnout')).toBeInTheDocument()
    expect(screen.getByText('Leading')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download report/i })).toBeInTheDocument()
  })

  it('supports adding members by email, updating display name, and deleting drafts', async () => {
    const organizationId = 'c0e1c0de-0000-4000-8000-000000000004'
    const startsAt = new Date(Date.now() + 60 * 60 * 1000).toISOString()
    const endsAt = new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString()
    apiMocks.getMyOrganizations.mockResolvedValue([
      {
        id: organizationId,
        name: 'Test organization',
        timezone: 'UTC',
        is_active: true,
        role: 'org_admin',
      },
    ])
    apiMocks.getOrganizationMembers.mockResolvedValue([])
    apiMocks.addOrganizationMember.mockResolvedValue({
      id: 'c0e1c0de-0000-4000-8000-000000000010',
      organization_id: organizationId,
      user_id: 'c0e1c0de-0000-4000-8000-000000000011',
      role: 'voter',
      is_active: true,
      email: 'student@school.edu',
      display_name: 'Student',
    })
    apiMocks.updateProfile.mockResolvedValue({
      id: testSession.user.id,
      email: testSession.user.email,
      display_name: 'Dr. Karunakar',
      is_active: true,
      is_platform_admin: false,
    })
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: organizationId,
        title: 'Draft council election',
        description: null,
        instructions: null,
        timezone: 'UTC',
        starts_at: startsAt,
        ends_at: endsAt,
        status: 'draft',
      },
    ])
    apiMocks.getElectionAccess.mockResolvedValue({ can_manage: true, can_view_turnout: true })
    apiMocks.getElectionVoters.mockResolvedValue([
      {
        voter_id: 'c0e1c0de-0000-4000-8000-000000000011',
        email: 'student@school.edu',
        display_name: 'Student',
        is_eligible: true,
      },
    ])
    apiMocks.deleteElection.mockResolvedValue(undefined)
    apiMocks.deleteCandidate.mockResolvedValue(undefined)

    renderWorkspace()

    fireEvent.change(await screen.findByLabelText('Display name'), {
      target: { value: 'Dr. Karunakar' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save name' }))
    await waitFor(() => {
      expect(apiMocks.updateProfile).toHaveBeenCalledWith('Dr. Karunakar')
    })

    fireEvent.change(screen.getByLabelText('Email or user UUID'), {
      target: { value: 'student@school.edu' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add membership' }))
    await waitFor(() => {
      expect(apiMocks.addOrganizationMember).toHaveBeenCalledWith(organizationId, {
        email: 'student@school.edu',
        role: 'voter',
      })
    })

    expect(await screen.findByText('Eligible voters (1)')).toBeInTheDocument()
    const confirmDelete = vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: 'Delete candidate' }))
    await waitFor(() => {
      expect(apiMocks.deleteCandidate).toHaveBeenCalledWith(electionId, candidateId)
    })

    fireEvent.click(screen.getByRole('button', { name: 'Delete draft' }))
    await waitFor(() => {
      expect(apiMocks.deleteElection).toHaveBeenCalledWith(electionId)
    })
    confirmDelete.mockRestore()
  })

  it('signs out and clears the authenticated workspace', async () => {
    const { onSignOut } = renderWorkspace()

    fireEvent.click(await screen.findByRole('button', { name: /sign out/i }))

    await waitFor(() => {
      expect(authMocks.signOut).toHaveBeenCalledOnce()
      expect(onSignOut).toHaveBeenCalledOnce()
    })
    expect(apiMocks.setAccessToken).toHaveBeenCalledWith(null)
  })

  it('lets organization admins edit details and manage member roles', async () => {
    const organizationId = 'c0e1c0de-0000-4000-8000-000000000004'
    const memberId = 'c0e1c0de-0000-4000-8000-000000000005'
    apiMocks.getMyOrganizations.mockResolvedValue([
      {
        id: organizationId,
        name: 'Test organization',
        timezone: 'UTC',
        is_active: true,
        role: 'org_admin',
      },
    ])
    apiMocks.getOrganizationMembers.mockResolvedValue([
      {
        id: 'c0e1c0de-0000-4000-8000-000000000006',
        organization_id: organizationId,
        user_id: memberId,
        role: 'voter',
        is_active: true,
      },
    ])
    apiMocks.updateOrganization.mockResolvedValue({
      id: organizationId,
      name: 'Renamed organization',
      timezone: 'UTC',
      is_active: true,
    })
    apiMocks.updateOrganizationMemberRole.mockResolvedValue({
      id: 'c0e1c0de-0000-4000-8000-000000000006',
      organization_id: organizationId,
      user_id: memberId,
      role: 'auditor',
      is_active: true,
    })
    apiMocks.removeOrganizationMember.mockResolvedValue(undefined)
    renderWorkspace()

    expect(await screen.findByRole('region', { name: 'Organization audit history' }))
      .toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Action type'), {
      target: { value: 'election.updated' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
    await waitFor(() => {
      expect(apiMocks.getOrganizationAudit).toHaveBeenLastCalledWith(
        organizationId,
        expect.objectContaining({ event_type: 'election.updated' }),
      )
    })

    fireEvent.change(await screen.findByLabelText('Edit organization name'), {
      target: { value: 'Renamed organization' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save organization' }))
    await waitFor(() => {
      expect(apiMocks.updateOrganization).toHaveBeenCalledWith(organizationId, {
        name: 'Renamed organization',
        timezone: 'UTC',
      })
    })

    fireEvent.change(await screen.findByRole('combobox', { name: `Role for ${memberId}` }), {
      target: { value: 'auditor' },
    })
    await waitFor(() => {
      expect(apiMocks.updateOrganizationMemberRole).toHaveBeenCalledWith(
        organizationId,
        memberId,
        'auditor',
      )
    })

    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => {
      expect(apiMocks.removeOrganizationMember).toHaveBeenCalledWith(organizationId, memberId)
    })
  })

  it('lets election managers edit draft details and candidate information', async () => {
    const startsAt = new Date(Date.now() + 60 * 60 * 1000).toISOString()
    const endsAt = new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString()
    apiMocks.getMyOrganizations.mockResolvedValue([
      {
        id: 'c0e1c0de-0000-4000-8000-000000000004',
        name: 'Test organization',
        timezone: 'UTC',
        is_active: true,
        role: 'org_admin',
      },
    ])
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: 'c0e1c0de-0000-4000-8000-000000000004',
        title: 'Board election',
        description: 'Current description',
        instructions: 'Current instructions',
        timezone: 'UTC',
        starts_at: startsAt,
        ends_at: endsAt,
        status: 'draft',
      },
    ])
    apiMocks.getElectionAccess.mockResolvedValue({ can_manage: true, can_view_turnout: true })
    apiMocks.getCandidates.mockResolvedValue([
      {
        id: candidateId,
        election_id: electionId,
        name: 'Candidate A',
        biography: null,
        affiliation: null,
        is_active: true,
      },
    ])
    apiMocks.updateElection.mockResolvedValue({
      id: electionId,
      organization_id: 'c0e1c0de-0000-4000-8000-000000000004',
      title: 'Updated board election',
      description: 'Current description',
      instructions: 'Current instructions',
      timezone: 'UTC',
      starts_at: startsAt,
      ends_at: endsAt,
      status: 'draft',
    })
    apiMocks.updateCandidate.mockResolvedValue({
      id: candidateId,
      election_id: electionId,
      name: 'Candidate A',
      biography: 'A short biography',
      affiliation: 'Independent',
      is_active: true,
    })
    apiMocks.removeVoter.mockResolvedValue(undefined)
    apiMocks.updateElectionStatus.mockResolvedValue(undefined)
    renderWorkspace()

    const voterId = 'c0e1c0de-0000-4000-8000-000000000008'
    fireEvent.change(await screen.findByLabelText('Assign eligible voter UUID'), {
      target: { value: voterId },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Remove eligibility' }))
    await waitFor(() => {
      expect(apiMocks.removeVoter).toHaveBeenCalledWith(electionId, voterId)
    })

    const confirmCancel = vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel election' }))
    await waitFor(() => {
      expect(apiMocks.updateElectionStatus).toHaveBeenCalledWith(electionId, 'cancel')
    })
    expect(confirmCancel).toHaveBeenCalledOnce()
    confirmCancel.mockRestore()

    fireEvent.change(await screen.findByLabelText('Edit election title'), {
      target: { value: 'Updated board election' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save election' }))
    await waitFor(() => {
      expect(apiMocks.updateElection).toHaveBeenCalledWith(
        electionId,
        expect.objectContaining({ title: 'Updated board election' }),
      )
    })

    fireEvent.change(await screen.findByLabelText('Candidate biography'), {
      target: { value: 'A short biography' },
    })
    fireEvent.change(screen.getByLabelText('Candidate affiliation'), {
      target: { value: 'Independent' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save candidate' }))
    await waitFor(() => {
      expect(apiMocks.updateCandidate).toHaveBeenCalledWith(
        electionId,
        candidateId,
        expect.objectContaining({
          biography: 'A short biography',
          affiliation: 'Independent',
          is_active: true,
        }),
      )
    })
  })

  it('previews voter CSV data before confirming the import', async () => {
    const organizationId = 'c0e1c0de-0000-4000-8000-000000000004'
    apiMocks.getMyOrganizations.mockResolvedValue([
      {
        id: organizationId,
        name: 'Test organization',
        timezone: 'UTC',
        is_active: true,
        role: 'org_admin',
      },
    ])
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: organizationId,
        title: 'Board election',
        description: null,
        instructions: null,
        timezone: 'UTC',
        starts_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        ends_at: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(),
        status: 'draft',
      },
    ])
    apiMocks.getElectionAccess.mockResolvedValue({ can_manage: true, can_view_turnout: true })
    apiMocks.previewVoterCsv.mockResolvedValue({
      rows: [{
        row_number: 2,
        email: 'voter@example.test',
        status: 'ready',
        message: null,
      }],
      ready_count: 1,
      already_assigned_count: 0,
      invalid_count: 0,
    })
    apiMocks.importVoterCsv.mockResolvedValue({
      imported_count: 1,
      reactivated_count: 0,
      already_assigned_count: 0,
    })
    renderWorkspace()

    const file = new File(['email\nvoter@example.test\n'], 'voters.csv', {
      type: 'text/csv',
    })
    fireEvent.change(await screen.findByLabelText('Voter CSV'), {
      target: { files: [file] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }))
    expect(await screen.findByText('Row 2: voter@example.test')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm import' }))

    await waitFor(() => {
      expect(apiMocks.previewVoterCsv).toHaveBeenCalledWith(electionId, file)
      expect(apiMocks.importVoterCsv).toHaveBeenCalledWith(electionId, file)
    })
    expect(await screen.findByRole('status')).toHaveTextContent('Imported 1')
  })

  it('lists private notifications and marks an item as read', async () => {
    apiMocks.getMyNotifications.mockResolvedValue({
      items: [{
        id: 'c0e1c0de-0000-4000-8000-000000000007',
        organization_id: 'c0e1c0de-0000-4000-8000-000000000004',
        election_id: electionId,
        event_type: 'election.opened',
        title: 'Voting is open',
        body: 'Voting is now open for Board election.',
        created_at: '2026-12-01T10:00:00Z',
        read_at: null,
      }],
      total: 1,
      unread_count: 1,
      limit: 10,
      offset: 0,
      has_more: false,
    })
    renderWorkspace()

    fireEvent.click(await screen.findByRole('button', { name: /notifications/i }))
    expect(await screen.findByText('Voting is now open for Board election.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /mark read/i }))

    await waitFor(() => {
      expect(apiMocks.markNotificationRead).toHaveBeenCalledWith(
        'c0e1c0de-0000-4000-8000-000000000007',
        expect.anything(),
      )
    })
  })

  it('subscribes only to the signed-in user notification rows', async () => {
    renderWorkspace()

    fireEvent.click(await screen.findByRole('button', { name: /notifications/i }))

    await waitFor(() => {
      expect(authMocks.channel).toHaveBeenCalledWith(
        `user-notifications:${testSession.user.id}`,
      )
    })
    expect(authMocks.setRealtimeAuth).toHaveBeenCalledWith(testSession.access_token)
    expect(authMocks.on).toHaveBeenCalledWith(
      'postgres_changes',
      expect.objectContaining({
        table: 'notifications',
        filter: `recipient_id=eq.${testSession.user.id}`,
      }),
      expect.any(Function),
    )
  })
})
