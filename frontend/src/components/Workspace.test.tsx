import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { Session } from '@supabase/supabase-js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Workspace from './Workspace'

const apiMocks = vi.hoisted(() => ({
  addCandidate: vi.fn(),
  addOrganizationMember: vi.fn(),
  assignElectionManager: vi.fn(),
  assignVoter: vi.fn(),
  castVote: vi.fn(),
  createElection: vi.fn(),
  createOrganization: vi.fn(),
  getBallot: vi.fn(),
  getCandidates: vi.fn(),
  getElections: vi.fn(),
  getElectionAccess: vi.fn(),
  getEligibility: vi.fn(),
  getMyOrganizations: vi.fn(),
  getProfile: vi.fn(),
  getResults: vi.fn(),
  getTurnout: vi.fn(),
  setAccessToken: vi.fn(),
  updateElectionStatus: vi.fn(),
}))

vi.mock('../services/api', () => ({
  ...apiMocks,
  getApiErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : 'Something went wrong.',
}))

vi.mock('../services/auth', () => ({
  supabase: { auth: { signOut: vi.fn() } },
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

  return render(
    <QueryClientProvider client={queryClient}>
      <Workspace session={testSession} onSignOut={vi.fn()} />
    </QueryClientProvider>,
  )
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
})
