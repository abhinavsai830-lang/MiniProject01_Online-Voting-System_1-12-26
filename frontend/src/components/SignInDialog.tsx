import { useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, LockKeyhole, X } from 'lucide-react'
import { getApiErrorMessage } from '../services/api'
import { supabase, supabaseConfigurationError } from '../services/auth'

interface SignInDialogProps {
  onClose: () => void
}

function SignInDialog({ onClose }: SignInDialogProps) {
  const [mode, setMode] = useState<'sign-in' | 'sign-up'>('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [confirmationEmail, setConfirmationEmail] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!supabase) return
    setError('')
    setNotice('')
    setSubmitting(true)
    try {
      const normalizedEmail = email.trim()
      if (mode === 'sign-up') {
        const { data, error: signUpError } = await supabase.auth.signUp({
          email: normalizedEmail,
          password,
          options: { emailRedirectTo: window.location.origin },
        })
        if (signUpError) {
          const message = getApiErrorMessage(signUpError)
          setError(
            /already (?:registered|exists)/i.test(message)
              ? 'Unable to create the account. If you already have an account, sign in instead.'
              : message,
          )
        } else if (data.session) {
          setPassword('')
          onClose()
        } else {
          setPassword('')
          setConfirmationEmail(normalizedEmail)
          setNotice(
            'If this address can be registered, check your email for a confirmation link. ' +
              'After confirming, return here to sign in.',
          )
        }
      } else {
        const { data, error: signInError } = await supabase.auth.signInWithPassword({
          email: normalizedEmail,
          password,
        })
        if (signInError) {
          const errorCode =
            'code' in signInError && typeof signInError.code === 'string'
              ? signInError.code
              : ''
          if (errorCode === 'email_not_confirmed' || /email not confirmed/i.test(signInError.message)) {
            setConfirmationEmail(normalizedEmail)
            setNotice(
              'Confirm your email using the link in your inbox. You can resend the confirmation below.',
            )
          } else {
            setError(getApiErrorMessage(signInError))
          }
        } else if (data.session) {
          setPassword('')
          onClose()
        } else {
          setPassword('')
          setConfirmationEmail(normalizedEmail)
          setNotice(
            'If this account requires email confirmation, follow the link in your inbox ' +
              'and then sign in again.',
          )
        }
      }
    } catch (signInError) {
      setError(getApiErrorMessage(signInError))
    } finally {
      setSubmitting(false)
    }
  }

  async function resendConfirmation() {
    if (!supabase || !confirmationEmail) return
    setError('')
    setNotice('')
    setSubmitting(true)
    try {
      const { error: resendError } = await supabase.auth.resend({
        type: 'signup',
        email: confirmationEmail,
        options: { emailRedirectTo: window.location.origin },
      })
      if (resendError) {
        setError(getApiErrorMessage(resendError))
      } else {
        setNotice(
          'If confirmation is still required, a new link has been sent to your email.',
        )
      }
    } catch (resendError) {
      setError(getApiErrorMessage(resendError))
    } finally {
      setSubmitting(false)
    }
  }

  function changeMode(nextMode: 'sign-in' | 'sign-up') {
    setMode(nextMode)
    setPassword('')
    setConfirmationEmail(null)
    setError('')
    setNotice('')
  }

  return (
    <div className="dialog-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section
        className="signin-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="signin-title"
      >
        <button className="dialog-close" type="button" aria-label="Close sign in" onClick={onClose}>
          <X size={18} />
        </button>
        <span className="dialog-mark"><LockKeyhole size={19} /></span>
        <p className="section-kicker">Secure access</p>
        <h2 id="signin-title">
          {confirmationEmail
            ? 'Check your email.'
            : mode === 'sign-in'
              ? 'Welcome back.'
              : 'Create your account.'}
        </h2>
        <p className="dialog-intro">
          {confirmationEmail
            ? 'Email confirmation may be required before you can sign in.'
            : mode === 'sign-in'
              ? 'Sign in to access your organization workspace.'
              : 'Register with email and password. Organization access is assigned separately.'}
        </p>
        {supabase ? (
          confirmationEmail ? (
            <div className="signin-form">
              {notice && <p className="configuration-note" role="status">{notice}</p>}
              {error && <p className="form-error" role="alert">{error}</p>}
              <button
                className="button button-primary signin-submit"
                type="button"
                disabled={submitting}
                onClick={() => void resendConfirmation()}
              >
                {submitting ? 'Sending…' : 'Resend confirmation email'}
              </button>
              <button
                className="auth-mode-toggle"
                type="button"
                onClick={() => changeMode('sign-in')}
              >
                Back to sign in
              </button>
            </div>
          ) : (
            <>
              <form className="signin-form" onSubmit={(event) => void submit(event)}>
                <label>
                  Email address
                  <input
                    type="email"
                    autoComplete="username"
                    autoFocus
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    required
                  />
                </label>
                <label>
                  Password
                  <input
                    type="password"
                    autoComplete={mode === 'sign-up' ? 'new-password' : 'current-password'}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    required
                  />
                </label>
                {error && <p className="form-error" role="alert">{error}</p>}
                <button className="button button-primary signin-submit" disabled={submitting}>
                  {submitting
                    ? mode === 'sign-up' ? 'Creating account…' : 'Signing in…'
                    : mode === 'sign-up' ? 'Create account' : 'Sign in'}
                  <ArrowRight size={16} />
                </button>
              </form>
              <button
                className="auth-mode-toggle"
                type="button"
                onClick={() => changeMode(mode === 'sign-in' ? 'sign-up' : 'sign-in')}
              >
                {mode === 'sign-in' ? 'New here? Create an account' : 'Already registered? Sign in'}
              </button>
            </>
          )
        ) : (
          <p className="configuration-note" role="status">
            {supabaseConfigurationError ?? 'Supabase authentication is unavailable.'}
          </p>
        )}
      </section>
    </div>
  )
}

export default SignInDialog
