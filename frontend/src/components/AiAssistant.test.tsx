import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { Session } from '@supabase/supabase-js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Workspace from './Workspace'

const apiMocks = vi.hoisted(() => ({
  addCandidate: vi.fn(),
  addOrganizationMember: vi.fn(),
  askAiAssistant: vi.fn(),
  assignElectionManager: vi.fn(),
  assignVoter: vi.fn(),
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
  updateCandidate: vi.fn(),
  updateElection: vi.fn(),
  updateElectionStatus: vi.fn(),
  updateOrganization: vi.fn(),
  updateOrganizationMemberRole: vi.fn(),
  updateProfile: vi.fn(),
}))

vi.mock('../services/api', () => ({
  ...apiMocks,
  getApiErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : 'Something went wrong.',
}))

vi.mock('../services/auth', () => ({
  supabase: {
    auth: { signOut: vi.fn().mockResolvedValue({ error: null }) },
    realtime: { setAuth: vi.fn() },
    channel: vi.fn(() => ({
      on: vi.fn().mockReturnThis(),
      subscribe: vi.fn().mockReturnValue({}),
    })),
    removeChannel: vi.fn(),
  },
}))

const orgId = 'c0e1c0de-0000-4000-8000-000000000004'
const electionId = 'c0e1c0de-0000-4000-8000-000000000001'
const session = {
  access_token: 'test-token',
  token_type: 'bearer',
  expires_in: 3600,
  expires_at: 1_893_456_000,
  refresh_token: 'refresh',
  user: {
    id: 'c0e1c0de-0000-4000-8000-000000000003',
    app_metadata: {},
    user_metadata: {},
    aud: 'authenticated',
    created_at: '2026-01-01T00:00:00Z',
    email: 'voter@campus.test',
  },
} satisfies Session

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <Workspace session={session} onSignOut={vi.fn()} />
    </QueryClientProvider>,
  )
}

afterEach(cleanup)

describe('AI election assistant integration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiMocks.getProfile.mockResolvedValue({
      id: session.user.id,
      email: session.user.email,
      display_name: null,
      is_active: true,
      is_platform_admin: false,
    })
    apiMocks.getMyOrganizations.mockResolvedValue([
      { id: orgId, name: 'Campus Council', timezone: 'UTC', is_active: true, role: 'voter' },
    ])
    apiMocks.getElections.mockResolvedValue([
      {
        id: electionId,
        organization_id: orgId,
        title: 'Spring Senate Election',
        description: 'Annual vote',
        instructions: 'Pick one candidate.',
        timezone: 'UTC',
        starts_at: '2026-12-01T00:00:00Z',
        ends_at: '2026-12-03T00:00:00Z',
        status: 'active',
      },
    ])
    apiMocks.getElectionAccess.mockResolvedValue({ can_manage: false, can_view_turnout: false })
    apiMocks.getCandidates.mockResolvedValue([])
    apiMocks.getEligibility.mockResolvedValue({
      election_id: electionId,
      eligible: true,
      has_participated: false,
    })
    apiMocks.getBallot.mockResolvedValue([])
    apiMocks.getMyNotifications.mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
      limit: 10,
      offset: 0,
      has_more: false,
    })
    apiMocks.getOrganizationAudit.mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
      has_more: false,
    })
  })

  it('hides the AI assistant when the backend feature flag is disabled', async () => {
    apiMocks.getAiStatus.mockResolvedValue({
      enabled: false,
      admin_drafting_enabled: false,
      provider_configured: false,
    })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Spring Senate Election' })
    expect(screen.queryByRole('button', { name: /election assistant/i })).not.toBeInTheDocument()
  })

  it('opens the chat widget, sends a suggested question, and renders source references', async () => {
    apiMocks.getAiStatus.mockResolvedValue({
      enabled: true,
      admin_drafting_enabled: false,
      provider_configured: true,
    })
    apiMocks.askAiAssistant.mockResolvedValue({
      answer: 'Voting is open from Dec 1 to Dec 3 UTC.',
      sources: [
        {
          title: 'Election: Spring Senate Election',
          kind: 'election',
          reference: `/api/v1/elections/${electionId}`,
        },
      ],
      grounded: true,
      fallback_used: false,
      refused_reason: null,
    })

    renderWorkspace()
    await screen.findByRole('heading', { name: 'Spring Senate Election' })
    const launcher = await screen.findByRole('button', { name: /election assistant/i })
    fireEvent.click(launcher)

    expect(screen.getByRole('region', { name: 'AI Election Assistant' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'When does the election start and end?' }))

    expect(await screen.findByText('Voting is open from Dec 1 to Dec 3 UTC.')).toBeInTheDocument()
    expect(screen.getByText('Election: Spring Senate Election')).toBeInTheDocument()
    expect(apiMocks.askAiAssistant).toHaveBeenCalledWith(
      expect.objectContaining({
        question: 'When does the election start and end?',
        organization_id: orgId,
        election_id: electionId,
      }),
    )

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByRole('region', { name: 'AI Election Assistant' })).not.toBeInTheDocument()
    })
  })

  it('renders admin AI drafting panel for managers without auto-publishing', async () => {
    apiMocks.getMyOrganizations.mockResolvedValue([
      { id: orgId, name: 'Campus Council', timezone: 'UTC', is_active: true, role: 'org_admin' },
    ])
    apiMocks.getOrganizationMembers.mockResolvedValue([])
    apiMocks.getElectionAccess.mockResolvedValue({ can_manage: true, can_view_turnout: true })
    apiMocks.getElectionVoters.mockResolvedValue([])
    apiMocks.getTurnout.mockResolvedValue({
      election_id: electionId,
      eligible_voters: 0,
      participants: 0,
      percentage: 0,
    })
    apiMocks.getAiStatus.mockResolvedValue({
      enabled: true,
      admin_drafting_enabled: true,
      provider_configured: false,
    })
    apiMocks.generateAdminAiDraft.mockResolvedValue({
      draft_type: 'announcement',
      title: 'Announcement: Spring Senate Election',
      content: 'Voting opens Dec 1 UTC.',
      sources: [],
      requires_admin_review: true,
      fallback_used: false,
    })

    renderWorkspace()
    expect(await screen.findByRole('region', { name: 'Admin AI drafting assistant' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Generate draft' }))

    expect(await screen.findByText('Announcement: Spring Senate Election')).toBeInTheDocument()
    expect(screen.getByText('Voting opens Dec 1 UTC.')).toBeInTheDocument()
    expect(screen.getByText(/requires administrator review/i)).toBeInTheDocument()
  })
})
