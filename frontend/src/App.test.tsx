import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { Session } from '@supabase/supabase-js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import App from './App'

const authMocks = vi.hoisted(() => ({
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
  signInWithPassword: vi.fn(),
  signUp: vi.fn(),
  resend: vi.fn(),
  signOut: vi.fn(),
  setRealtimeAuth: vi.fn(),
  channel: vi.fn(() => ({
    on: vi.fn().mockReturnThis(),
    subscribe: vi.fn().mockReturnValue({}),
  })),
  removeChannel: vi.fn(),
}))

const apiMocks = vi.hoisted(() => ({
  getHealth: vi.fn(),
  getAiStatus: vi.fn(),
  getMyNotifications: vi.fn(),
  getProfile: vi.fn(),
  getMyOrganizations: vi.fn(),
  getElectionAccess: vi.fn(),
  setAccessToken: vi.fn(),
  markNotificationRead: vi.fn(),
}))

vi.mock('./services/auth', () => ({
  supabase: {
    auth: {
      getSession: authMocks.getSession,
      onAuthStateChange: authMocks.onAuthStateChange,
      signInWithPassword: authMocks.signInWithPassword,
      signUp: authMocks.signUp,
      resend: authMocks.resend,
      signOut: authMocks.signOut,
    },
    realtime: { setAuth: authMocks.setRealtimeAuth },
    channel: authMocks.channel,
    removeChannel: authMocks.removeChannel,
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
  getElectionVoters: vi.fn(),
  getEligibility: vi.fn(),
  getResults: vi.fn(),
  getTurnout: vi.fn(),
  askAiAssistant: vi.fn(),
  generateAdminAiDraft: vi.fn(),
  deleteCandidate: vi.fn(),
  deleteElection: vi.fn(),
  updateProfile: vi.fn(),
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

function makeSession(accessToken: string): Session {
  return {
    access_token: accessToken,
    token_type: 'bearer',
    expires_in: 3600,
    expires_at: 1_893_456_000,
    refresh_token: 'test-refresh-token',
    user: {
      id: 'user-id',
      app_metadata: { provider: 'email', providers: ['email'] },
      user_metadata: {},
      aud: 'authenticated',
      created_at: '2026-01-01T00:00:00Z',
      email: 'voter@example.com',
    },
  }
}

function getAuthStateCallback() {
  const callback = authMocks.onAuthStateChange.mock.calls[0]?.[0]
  if (!callback) throw new Error('Supabase auth listener was not registered')
  return callback
}

afterEach(cleanup)

describe('landing page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiMocks.getHealth.mockResolvedValue({ status: 'ok', service: 'Voting API' })
    apiMocks.getAiStatus.mockResolvedValue({
      enabled: false,
      admin_drafting_enabled: false,
      provider_configured: false,
    })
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

    const dialog = await screen.findByRole('dialog')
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

  it('offers email confirmation resend when sign-in requires confirmation', async () => {
    authMocks.signInWithPassword.mockResolvedValue({
      data: { user: null, session: null },
      error: { code: 'email_not_confirmed', message: 'Email not confirmed' },
    })
    authMocks.resend.mockResolvedValue({ data: {}, error: null })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))

    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'test-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Sign in' }))

    expect(await within(dialog).findByText(/confirm your email using the link/i)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Resend confirmation email' }))
    await waitFor(() => expect(authMocks.resend).toHaveBeenCalledWith({
      type: 'signup',
      email: 'voter@example.com',
      options: { emailRedirectTo: window.location.origin },
    }))
  })

  it('signs in with credentials and enters the protected workspace', async () => {
    const session = makeSession('signed-in-token')
    authMocks.signInWithPassword.mockResolvedValue({
      data: { user: session.user, session },
      error: null,
    })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'test-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(authMocks.signInWithPassword).toHaveBeenCalledOnce())
    act(() => getAuthStateCallback()('SIGNED_IN', session))

    expect(await screen.findByRole('heading', { name: 'Your elections' })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenLastCalledWith('signed-in-token')
  })

  it('registers accounts and handles email confirmation and resend', async () => {
    authMocks.signUp.mockResolvedValue({
      data: { user: { id: 'user-id' }, session: null },
      error: null,
    })
    authMocks.resend.mockResolvedValue({ data: {}, error: null })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))

    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'New here? Create an account' }))
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'new-voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'test-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create account' }))

    expect(await within(dialog).findByText(/if this address can be registered/i)).toBeInTheDocument()
    expect(authMocks.signUp).toHaveBeenCalledWith({
      email: 'new-voter@example.com',
      password: 'test-password',
      options: { emailRedirectTo: window.location.origin },
    })

    fireEvent.click(within(dialog).getByRole('button', { name: 'Resend confirmation email' }))
    await waitFor(() => expect(authMocks.resend).toHaveBeenCalledWith({
      type: 'signup',
      email: 'new-voter@example.com',
      options: { emailRedirectTo: window.location.origin },
    }))
    expect(await within(dialog).findByText(/a new link has been sent/i)).toBeInTheDocument()
  })

  it('does not disclose whether a registration email already exists', async () => {
    authMocks.signUp.mockResolvedValue({
      data: { user: null, session: null },
      error: new Error('User already registered'),
    })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))

    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'New here? Create an account' }))
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'test-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create account' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'Unable to create the account. If you already have an account, sign in instead.',
    )
    expect(within(dialog).queryByText('User already registered')).not.toBeInTheDocument()
  })

  it('enters the protected workspace when registration returns an active session', async () => {
    const session = makeSession('registered-token')
    authMocks.signUp.mockResolvedValue({
      data: { user: session.user, session },
      error: null,
    })
    renderApp()
    fireEvent.click(await screen.findByRole('button', { name: /sign in/i }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'New here? Create an account' }))
    fireEvent.change(within(dialog).getByLabelText('Email address'), {
      target: { value: 'new-voter@example.com' },
    })
    fireEvent.change(within(dialog).getByLabelText('Password'), {
      target: { value: 'test-password' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(authMocks.signUp).toHaveBeenCalledOnce())
    act(() => getAuthStateCallback()('SIGNED_IN', session))

    expect(await screen.findByRole('heading', { name: 'Your elections' })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenLastCalledWith('registered-token')
  })

  it('restores an existing session into the protected workspace', async () => {
    const session = makeSession('access-token')
    authMocks.getSession.mockResolvedValue({ data: { session }, error: null })

    renderApp()

    expect(await screen.findByRole('heading', { name: 'Your elections' })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenCalledWith('access-token')
    await waitFor(() => expect(apiMocks.getMyOrganizations).toHaveBeenCalled())
  })

  it('updates the API token on refresh and clears the protected workspace on sign-out', async () => {
    renderApp()
    await screen.findByText('API online')

    const onAuthStateChange = authMocks.onAuthStateChange.mock.calls[0]?.[0]
    if (!onAuthStateChange) throw new Error('Supabase auth listener was not registered')

    act(() => onAuthStateChange('SIGNED_IN', makeSession('initial-token')))
    expect(await screen.findByRole('heading', { name: 'Your elections' })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenLastCalledWith('initial-token')

    act(() => onAuthStateChange('TOKEN_REFRESHED', makeSession('refreshed-token')))
    expect(apiMocks.setAccessToken).toHaveBeenLastCalledWith('refreshed-token')

    act(() => onAuthStateChange('SIGNED_OUT', null))
    expect(await screen.findByRole('heading', { name: /every voice/i })).toBeInTheDocument()
    expect(apiMocks.setAccessToken).toHaveBeenLastCalledWith(null)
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
