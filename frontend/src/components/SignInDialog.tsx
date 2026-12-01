import { useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, LockKeyhole, X } from 'lucide-react'
import { getApiErrorMessage } from '../services/api'
import { supabase } from '../services/auth'

interface SignInDialogProps {
  onClose: () => void
}

function SignInDialog({ onClose }: SignInDialogProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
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
    setSubmitting(true)
    try {
      const { error: signInError } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      })
      if (signInError) setError(getApiErrorMessage(signInError))
      else onClose()
    } catch (signInError) {
      setError(getApiErrorMessage(signInError))
    } finally {
      setSubmitting(false)
    }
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
        <h2 id="signin-title">Welcome back.</h2>
        <p className="dialog-intro">
          Sign in with the account provisioned by your organization.
        </p>
        {supabase ? (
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
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </label>
            {error && <p className="form-error" role="alert">{error}</p>}
            <button className="button button-primary signin-submit" disabled={submitting}>
              {submitting ? 'Signing in…' : 'Sign in'} <ArrowRight size={16} />
            </button>
            <p className="form-footnote">Account creation is managed by your organization.</p>
          </form>
        ) : (
          <p className="configuration-note" role="status">
            Authentication is not configured. Set <code>VITE_SUPABASE_URL</code> and
            <code> VITE_SUPABASE_ANON_KEY</code> in the frontend environment, then rebuild.
          </p>
        )}
      </section>
    </div>
  )
}

export default SignInDialog
