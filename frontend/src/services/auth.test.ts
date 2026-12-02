import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const createClientMock = vi.hoisted(() => vi.fn())

vi.mock('@supabase/supabase-js', () => ({
  createClient: createClientMock,
}))

const supabaseUrl = 'https://project-ref.supabase.co'
const publishableKey = 'sb_publishable_test-key'
const legacyAnonKey = 'eyJhbGciOiJub25lIn0.eyJyb2xlIjoiYW5vbiJ9.signature'
const serviceRoleKey = 'eyJhbGciOiJub25lIn0.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.signature'

async function loadAuthModule() {
  vi.resetModules()
  return import('./auth')
}

beforeEach(() => {
  vi.stubEnv('VITE_SUPABASE_URL', supabaseUrl)
  vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', '')
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', '')
  createClientMock.mockReset()
})

afterEach(() => {
  vi.unstubAllEnvs()
})

describe('Supabase browser configuration', () => {
  it('initializes with the publishable key', async () => {
    vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', publishableKey)
    const { supabase, supabaseConfigurationError } = await loadAuthModule()

    expect(supabase).not.toBeNull()
    expect(supabaseConfigurationError).toBeNull()
    expect(createClientMock).toHaveBeenCalledWith(supabaseUrl, publishableKey)
  })

  it('falls back to the legacy anon key', async () => {
    vi.stubEnv('VITE_SUPABASE_ANON_KEY', legacyAnonKey)
    const { supabase } = await loadAuthModule()

    expect(supabase).not.toBeNull()
    expect(createClientMock).toHaveBeenCalledWith(supabaseUrl, legacyAnonKey)
  })

  it('prefers the publishable key when both keys are present', async () => {
    vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', publishableKey)
    vi.stubEnv('VITE_SUPABASE_ANON_KEY', legacyAnonKey)
    await loadAuthModule()

    expect(createClientMock).toHaveBeenCalledWith(supabaseUrl, publishableKey)
  })

  it('rejects insecure Supabase URLs in production', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_SUPABASE_URL', 'http://project-ref.supabase.co')
    vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', publishableKey)
    const { supabase, supabaseConfigurationError } = await loadAuthModule()

    expect(supabase).toBeNull()
    expect(supabaseConfigurationError).toMatch(/HTTPS in production/)
    expect(createClientMock).not.toHaveBeenCalled()
  })

  it.each([
    ['the Supabase URL', '', publishableKey],
    ['both browser keys', supabaseUrl, ''],
  ])('keeps the client null when %s are missing', async (_missing, url, key) => {
    vi.stubEnv('VITE_SUPABASE_URL', url)
    vi.stubEnv('VITE_SUPABASE_PUBLISHABLE_KEY', key)
    const { supabase, supabaseConfigurationError } = await loadAuthModule()

    expect(supabase).toBeNull()
    expect(supabaseConfigurationError).toMatch(/VITE_SUPABASE_URL/)
    expect(createClientMock).not.toHaveBeenCalled()
  })

  it.each([
    ['a Supabase secret key', 'VITE_SUPABASE_PUBLISHABLE_KEY', 'sb_secret_test-key'],
    ['a service-role JWT', 'VITE_SUPABASE_ANON_KEY', serviceRoleKey],
  ])('rejects %s as a browser credential', async (_description, variable, key) => {
    vi.stubEnv(variable, key)
    const { supabase, supabaseConfigurationError } = await loadAuthModule()

    expect(supabase).toBeNull()
    expect(supabaseConfigurationError).toMatch(/secret and service-role keys are not accepted/)
    expect(createClientMock).not.toHaveBeenCalled()
  })
})
