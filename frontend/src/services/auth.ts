import { createClient } from '@supabase/supabase-js'

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL?.trim()
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim()
const legacyAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim()
const browserKey = publishableKey || legacyAnonKey

function isValidSupabaseUrl(value: string): boolean {
  try {
    const url = new URL(value)
    return (
      (import.meta.env.PROD
        ? url.protocol === 'https:' &&
          !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) &&
          !url.hostname.endsWith('.localhost')
        : url.protocol === 'https:' || url.protocol === 'http:') &&
      url.hostname.length > 0 &&
      !url.username &&
      !url.password
    )
  } catch {
    return false
  }
}

function isPublicBrowserKey(value: string): boolean {
  if (value.startsWith('sb_publishable_')) return value.length > 'sb_publishable_'.length
  if (value.startsWith('sb_secret_')) return false

  const segments = value.split('.')
  if (segments.length !== 3 || !segments[1]) return false

  try {
    const base64 = segments[1].replace(/-/g, '+').replace(/_/g, '/')
    const payload = JSON.parse(atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, '=')))
    return (
      typeof payload === 'object' &&
      payload !== null &&
      'role' in payload &&
      payload.role === 'anon'
    )
  } catch {
    return false
  }
}

const missingConfigurationMessage =
  'Authentication configuration is incomplete. Set VITE_SUPABASE_URL and ' +
  'VITE_SUPABASE_PUBLISHABLE_KEY in the project-root .env.local file, then restart Vite or rebuild.'
const invalidUrlMessage =
  'VITE_SUPABASE_URL must use HTTPS in production and must not contain embedded credentials.'
const invalidKeyMessage =
  'Invalid Supabase browser key. Use a publishable key or legacy anon key; secret and service-role keys are not accepted.'

export const supabaseConfigurationError = !supabaseUrl || !browserKey
  ? missingConfigurationMessage
  : !isValidSupabaseUrl(supabaseUrl)
    ? invalidUrlMessage
    : !isPublicBrowserKey(browserKey)
      ? invalidKeyMessage
      : null

export const supabase =
  supabaseConfigurationError === null && supabaseUrl && browserKey
    ? createClient(supabaseUrl, browserKey)
    : null
