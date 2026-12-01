import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { Session } from '@supabase/supabase-js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import App from './App'

const authMocks = vi.hoisted(() => ({
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
  signInWithPassword: vi.fn(),
  signOut: vi.fn(),
}))

const apiMocks = vi.hoisted(() => ({
  getHealth: vi.fn(),
  getProfile: vi.fn(),
  getMyOrganizations: vi.fn(),
  getElectionAccess: vi.fn(),
  setAccessToken: vi.fn(),
}))

vi.mock('./services/auth', () => ({
  supabase: {
    auth: {
      getSession: authMocks.getSession,
      onAuthStateChange: authMocks.onAuthStateChange,
      signInWithPassword: authMocks.signInWithPassword,
      signOut: authMocks.signOut,
    },
  },
}))

vi.mock('./services/api', () => ({
  ...apiMocks,
  getApiErrorMessage: (error: unknown) =>
    error instanceof Error ? error.message : 'Something went wrong.',
  createOrganization: vi.fn(),
  createElection: vi.fn(),
  addCandidate: vi.fn(),
  addOrganizationMember: vi.fn(),
  assignElectionManager: vi.fn(),
  assignVoter: vi.fn(),
  castVote: vi.fn(),
  getBallot: vi.fn(),
  getCandidates: vi.fn(),
  getElections: vi.fn(),
  getEligibility: vi.fn(),
  getResults: vi.fn(),
  getTurnout: vi.fn(),
  updateElectionStatus: vi.fn(),
}))

function renderApp() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>,
  )
}

afterEach(cleanup)

describe('landing page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiMocks.getHealth.mockResolvedValue({ status: 'ok', service: 'Voting API' })
    apiMocks.getProfile.mockResolvedValue({
      id: 'user-id',
      email: 'voter@example.com',
      display_name: null,
      is_active: true,
      is_platform_admin: false,
    })
    apiMocks.getMyOrganizations.mockResolvedValue([])
    authMocks.getSession.mockResolvedValue({ data: { session: null }, error: null })
    authMocks.onAuthStateChange.mockReturnValue({
      data: { subscription: { unsubscribe: vi.fn() } },
    })
  })

  it('explains the product and reports the live API status', async () => {
    renderApp()

    expect(await screen.findByRole('heading', { name: /every voice/i })).toBeInTheDocument()
    expect(await screen.findByText('API online')).toBeInTheDocument()
    expect(screen.getByText(/no real elections/i)).toBeInTheDocument()
  })

  it('opens sign-in and reports credential errors', async () => {
    authMocks.signInWithPassword.mockResolvedValue({
      error: new Error('Invalid login credentials'),
    })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))

    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'incorrect-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Sign in' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'Invalid login credentials',
    )
    expect(authMocks.signInWithPassword).toHaveBeenCalledWith({
      email: 'voter@example.com',
      password: 'incorrect-password',
    })
  })

  it('restores an existing session into the protected workspace', async () => {
    const session = {
      access_token: 'access-token',
      token_type: 'bearer',
      expires_in: 3600,
      expires_at: 1_893_456_000,
      refresh_token: 'refresh-token',
      user: {
        id: 'user-id',
        app_metadata: { provider: 'email', providers: ['email'] },
        user_metadata: {},
        aud: 'authenticated',
        created_at: '2026-01-01T00:00:00Z',
      },
    } satisfies Session
    authMocks.getSession.mockResolvedValue({ data: { session }, error: null })

    renderApp()

    expect(await screen.findByRole('heading', { name: 'Your elections' })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenCalledWith('access-token')
    await waitFor(() => expect(apiMocks.getMyOrganizations).toHaveBeenCalled())
  })

  it('opens the mobile navigation on request', async () => {
    const { container } = renderApp()
    await screen.findByText('API online')
    const menuButton = container.querySelector<HTMLButtonElement>('.menu-toggle')
    expect(menuButton).not.toBeNull()
    if (!menuButton) return
    fireEvent.click(menuButton)

    expect(menuButton).toHaveAttribute('aria-expanded', 'true')
  })
})
