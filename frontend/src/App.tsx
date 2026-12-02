import { lazy, Suspense, useEffect, useState } from 'react'
import {
  ArrowDown,
  ArrowRight,
  Check,
  ChevronDown,
  CircleCheck,
  LockKeyhole,
  Menu,
  ShieldCheck,
  UsersRound,
  Vote,
  X,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import type { Session } from '@supabase/supabase-js'
import './App.css'
import { getApiErrorMessage, getHealth, setAccessToken } from './services/api'
import { supabase } from './services/auth'

const Workspace = lazy(() => import('./components/Workspace'))
const SignInDialog = lazy(() => import('./components/SignInDialog'))

const principles = [
  {
    icon: ShieldCheck,
    title: 'Integrity by design',
    description:
      'Election rules belong on the server, with clear lifecycle controls and an auditable record.',
  },
  {
    icon: LockKeyhole,
    title: 'Privacy taken seriously',
    description:
      'Participation and ballot choice are designed as separate data. That separation has limits, and we state them plainly.',
  },
  {
    icon: UsersRound,
    title: 'Made for real communities',
    description:
      'A focused foundation for schools, clubs, and associations—not a substitute for public-election certification.',
  },
]

function App() {
  const [menuOpen, setMenuOpen] = useState(false)
  const [session, setSession] = useState<Session | null>(null)
  const [authReady, setAuthReady] = useState(!supabase)
  const [signInOpen, setSignInOpen] = useState(false)
  const [authError, setAuthError] = useState('')

  useEffect(() => {
    if (!supabase) return

    let active = true
    let authEventReceived = false
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      authEventReceived = true
      if (!active) return
      setAccessToken(nextSession?.access_token ?? null)
      setSession(nextSession)
      setAuthError('')
      setAuthReady(true)
    })

    void supabase.auth.getSession()
      .then(({ data, error }) => {
        if (!active || authEventReceived) return
        if (error) {
          setAccessToken(null)
          setSession(null)
          setAuthError(getApiErrorMessage(error))
        } else {
          setAccessToken(data.session?.access_token ?? null)
          setSession(data.session)
        }
        setAuthReady(true)
      })
      .catch((error: unknown) => {
        if (!active || authEventReceived) return
        setAccessToken(null)
        setSession(null)
        setAuthError(getApiErrorMessage(error))
        setAuthReady(true)
      })

    return () => {
      active = false
      subscription.unsubscribe()
      setAccessToken(null)
    }
  }, [])

  const health = useQuery({
    queryKey: ['api-health'],
    queryFn: getHealth,
    retry: false,
    refetchInterval: 30_000,
    enabled: authReady && !session,
  })

  if (!authReady) {
    return <main className="auth-loading" role="status">Restoring your secure session…</main>
  }

  if (session) {
    return (
      <Suspense fallback={<main className="auth-loading" role="status">Loading workspace…</main>}>
        <Workspace session={session} onSignOut={() => setSession(null)} />
      </Suspense>
    )
  }

  function openSignIn() {
    setMenuOpen(false)
    setSignInOpen(true)
  }

  const apiStatus = health.isPending
    ? 'Checking API'
    : health.isSuccess
      ? 'API online'
      : 'API unavailable'

  return (
    <div className="site-shell">
      <header className="topbar">
        <a className="brand" href="#home" aria-label="Online Voting home">
          <span className="brand-mark" aria-hidden="true">
            <Vote size={19} strokeWidth={2.2} />
          </span>
          <span>ballot<span className="brand-period">.</span></span>
        </a>

        <button
          className="menu-toggle"
          type="button"
          aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? <X size={21} /> : <Menu size={21} />}
        </button>

        <nav className={menuOpen ? 'nav-links nav-open' : 'nav-links'} aria-label="Main navigation">
          <a href="#principles" onClick={() => setMenuOpen(false)}>Our principles</a>
          <a href="#how-it-works" onClick={() => setMenuOpen(false)}>How it works</a>
          <a href="#foundation" onClick={() => setMenuOpen(false)}>Project status</a>
          <button className="nav-cta" type="button" onClick={openSignIn}>
            Sign in <ArrowRight size={15} />
          </button>
        </nav>
      </header>

      <main id="home">
        {authError && <p className="auth-error content-width" role="alert">{authError}</p>}
        <section className="hero content-width">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> A thoughtful start to better elections</div>
            <h1>Every voice.<br /><span>Counted with care.</span></h1>
            <p className="hero-description">
              A clear, privacy-conscious voting platform in the making for the schools,
              clubs, and communities that bring us together.
            </p>
            <div className="hero-actions">
              <a className="button button-primary" href="#how-it-works">
                See how it works <ArrowDown size={16} />
              </a>
              <a className="text-link" href="#principles">What we believe <ArrowRight size={15} /></a>
            </div>
            <div className="hero-note">
              <ShieldCheck size={17} />
              <span>Built for institutional elections. Honest about what it takes to earn trust.</span>
            </div>
          </div>

          <div className="hero-art" aria-label="Illustration of the planned voting process">
            <div className="art-glow" />
            <div className="ballot-card">
              <div className="ballot-card-top">
                <span className="mini-brand"><span className="mini-brand-mark"><Vote size={12} /></span> BALLOT</span>
                <span className="preview-tag">DESIGN PREVIEW</span>
              </div>
              <div className="ballot-card-body">
                <span className="card-kicker">A considered process</span>
                <h2>Trust is built<br />into every step.</h2>
                <p>From verified eligibility to a careful, transparent count.</p>
                <div className="process-list">
                  <div className="process-row">
                    <span className="process-icon"><UsersRound size={15} /></span>
                    <span><strong>Eligible voters</strong><small>Confirmed before voting opens</small></span>
                    <Check size={15} className="process-check" />
                  </div>
                  <div className="process-connector" />
                  <div className="process-row">
                    <span className="process-icon process-icon-dark"><LockKeyhole size={15} /></span>
                    <span><strong>Private participation</strong><small>Ballot choice kept separate</small></span>
                    <ChevronDown size={15} className="process-chevron" />
                  </div>
                  <div className="process-connector" />
                  <div className="process-row">
                    <span className="process-icon process-icon-gold"><CircleCheck size={15} /></span>
                    <span><strong>Results, when ready</strong><small>Published after the election closes</small></span>
                    <span className="process-pending">LATER</span>
                  </div>
                </div>
              </div>
              <div className="card-footer">
                    <span className="card-footer-dot" /> Test deployment only · no real elections
              </div>
            </div>
            <div className="art-caption"><span className="caption-line" /> A calmer, clearer way to participate.</div>
          </div>
          <div className="hero-scribble" aria-hidden="true">✳</div>
        </section>

        <section className="principles-section" id="principles">
          <div className="content-width">
            <div className="section-heading">
              <div>
                <span className="section-kicker">A better kind of ballot</span>
                <h2>Good elections start<br />with good foundations.</h2>
              </div>
              <p>Security and privacy aren’t finishing touches. They shape the decisions we make from day one.</p>
            </div>
            <div className="principle-grid">
              {principles.map(({ icon: Icon, title, description }, index) => (
                <article className="principle-card" key={title}>
                  <span className="principle-number">0{index + 1}</span>
                  <span className="principle-icon"><Icon size={20} strokeWidth={1.8} /></span>
                  <h3>{title}</h3>
                  <p>{description}</p>
                  <span className="principle-rule" />
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="steps-section" id="how-it-works">
          <div className="content-width steps-layout">
            <div className="steps-intro">
              <span className="section-kicker">Simple for everyone</span>
              <h2>Clear steps.<br />Confident choices.</h2>
              <p>The experience should feel easy. The safeguards behind it should be anything but an afterthought.</p>
              <a className="text-link" href="#foundation">See what’s in progress <ArrowRight size={15} /></a>
            </div>
            <div className="steps-list">
              <article className="step">
                <span className="step-index">01</span>
                <div><h3>Set up with care</h3><p>Organizers define the election, candidates, and who is eligible.</p></div>
                <span className="step-status">CORE BUILT</span>
              </article>
              <article className="step">
                <span className="step-index">02</span>
                <div><h3>Make your choice</h3><p>Eligible voters review the information and confirm their selection.</p></div>
                <span className="step-status">CORE BUILT</span>
              </article>
              <article className="step">
                <span className="step-index">03</span>
                <div><h3>Count. Then share.</h3><p>Results are checked and published only after voting has closed.</p></div>
                <span className="step-status">CORE BUILT</span>
              </article>
            </div>
          </div>
        </section>

        <section className="foundation-section" id="foundation">
          <div className="content-width foundation-panel">
            <div className="foundation-copy">
              <span className="section-kicker">A transparent work in progress</span>
              <h2>Trust isn’t a tagline.<br />It’s the work.</h2>
              <p>
                We’re building the foundation first: documented architecture, clear privacy
                boundaries, and a tested service that reports its actual health.
              </p>
              <div className="foundation-status">
                <span className={health.isSuccess ? 'status-indicator status-good' : 'status-indicator'} />
                <span>{apiStatus}</span>
                <span className="status-divider">·</span>
                <span>Core workflows · validation pending</span>
              </div>
              {health.isError && <p className="status-help" role="status">Start the API to see its live status.</p>}
            </div>
            <div className="foundation-checklist" aria-label="Current project milestones">
              <div className="milestone milestone-done"><span className="milestone-icon"><Check size={14} /></span><span>Architecture &amp; privacy boundaries</span><span className="milestone-label">DONE</span></div>
              <div className="milestone milestone-done"><span className="milestone-icon"><Check size={14} /></span><span>API health &amp; database readiness</span><span className="milestone-label">DONE</span></div>
              <div className="milestone"><span className="milestone-icon milestone-empty" /><span>Authentication &amp; organization access</span><span className="milestone-label">BUILT</span></div>
              <div className="milestone"><span className="milestone-icon milestone-empty" /><span>Election setup &amp; voter eligibility</span><span className="milestone-label">BUILT</span></div>
              <div className="milestone"><span className="milestone-icon milestone-empty" /><span>Ballots, turnout &amp; published results</span><span className="milestone-label">BUILT</span></div>
              <div className="milestone"><span className="milestone-icon milestone-empty" /><span>Production hardening &amp; independent review</span><span className="milestone-label">OPEN</span></div>
            </div>
          </div>
        </section>
      </main>

      <footer className="footer">
        <div className="content-width footer-inner">
          <a className="brand footer-brand" href="#home">
            <span className="brand-mark" aria-hidden="true"><Vote size={17} /></span>
            <span>ballot<span className="brand-period">.</span></span>
          </a>
          <p>Thoughtful technology for the decisions we make together.</p>
          <span className="footer-status"><span className="footer-dot" /> Early access · not for public elections</span>
        </div>
      </footer>
      {signInOpen && (
        <Suspense fallback={<div className="auth-loading" role="status">Loading sign-in…</div>}>
          <SignInDialog onClose={() => setSignInOpen(false)} />
        </Suspense>
      )}
    </div>
  )
}

export default App
