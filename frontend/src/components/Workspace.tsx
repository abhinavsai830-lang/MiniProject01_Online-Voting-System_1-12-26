import { useMemo, useRef, useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleAlert,
  LogOut,
  Plus,
  ShieldCheck,
  Vote,
} from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Session } from '@supabase/supabase-js'
import {
  addCandidate,
  addOrganizationMember,
  assignElectionManager,
  assignVoter,
  castVote,
  createElection,
  createOrganization,
  getApiErrorMessage,
  getBallot,
  getCandidates,
  getElections,
  getElectionAccess,
  getEligibility,
  getMyOrganizations,
  getProfile,
  getResults,
  getTurnout,
  setAccessToken,
  updateElectionStatus,
  type OrganizationRole,
} from '../services/api'
import { supabase } from '../services/auth'
import './Workspace.css'

interface WorkspaceProps {
  session: Session
  onSignOut: () => void
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function Workspace({ session, onSignOut }: WorkspaceProps) {
  const queryClient = useQueryClient()
  const [organizationId, setOrganizationId] = useState('')
  const [electionId, setElectionId] = useState('')
  const [organizationName, setOrganizationName] = useState('')
  const [organizationTimezone, setOrganizationTimezone] = useState('UTC')
  const [electionTitle, setElectionTitle] = useState('')
  const [electionDescription, setElectionDescription] = useState('')
  const [electionInstructions, setElectionInstructions] = useState('')
  const [startTime, setStartTime] = useState('')
  const [endTime, setEndTime] = useState('')
  const [candidateName, setCandidateName] = useState('')
  const [memberId, setMemberId] = useState('')
  const [memberRole, setMemberRole] = useState<OrganizationRole>('voter')
  const [managerId, setManagerId] = useState('')
  const [voterId, setVoterId] = useState('')
  const [candidateSelection, setCandidateSelection] = useState('')
  const [voteConfirmed, setVoteConfirmed] = useState(false)
  const [voteLocked, setVoteLocked] = useState(false)
  const [receiptId, setReceiptId] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  const idempotencyKey = useRef<string | null>(null)

  const profileQuery = useQuery({ queryKey: ['profile'], queryFn: getProfile })
  const organizationsQuery = useQuery({
    queryKey: ['my-organizations'],
    queryFn: getMyOrganizations,
  })
  const organizations = useMemo(() => organizationsQuery.data ?? [], [organizationsQuery.data])
  const organization =
    organizations.find((item) => item.id === organizationId) ?? organizations[0]
  const activeOrganizationId = organization?.id ?? ''
  const isOrganizationAdmin = organization?.role === 'org_admin'

  const electionsQuery = useQuery({
    queryKey: ['elections', activeOrganizationId],
    queryFn: () => getElections(activeOrganizationId),
    enabled: Boolean(activeOrganizationId),
  })
  const elections = useMemo(() => electionsQuery.data ?? [], [electionsQuery.data])
  const election = elections.find((item) => item.id === electionId) ?? elections[0]
  const activeElectionId = election?.id ?? ''

  const candidatesQuery = useQuery({
    queryKey: ['candidates', activeElectionId],
    queryFn: () => getCandidates(activeElectionId),
    enabled: Boolean(activeElectionId),
  })
  const electionAccessQuery = useQuery({
    queryKey: ['election-access', activeElectionId],
    queryFn: () => getElectionAccess(activeElectionId),
    enabled: Boolean(activeElectionId),
  })
  const eligibilityQuery = useQuery({
    queryKey: ['eligibility', activeElectionId],
    queryFn: () => getEligibility(activeElectionId),
    enabled: Boolean(activeElectionId) && organization?.role === 'voter',
  })
  const canReadBallot =
    Boolean(activeElectionId) &&
    organization?.role === 'voter' &&
    eligibilityQuery.data?.eligible === true &&
    eligibilityQuery.data.has_participated === false &&
    election?.status === 'active'
  const ballotQuery = useQuery({
    queryKey: ['ballot', activeElectionId],
    queryFn: () => getBallot(activeElectionId),
    enabled: canReadBallot,
  })
  const resultsQuery = useQuery({
    queryKey: ['results', activeElectionId],
    queryFn: () => getResults(activeElectionId),
    enabled: Boolean(activeElectionId) && election?.status === 'results_published',
  })
  const turnoutQuery = useQuery({
    queryKey: ['turnout', activeElectionId],
    queryFn: () => getTurnout(activeElectionId),
    enabled: Boolean(activeElectionId) && electionAccessQuery.data?.can_view_turnout === true,
  })

  function reportError(error: unknown) {
    setActionNotice('')
    setActionError(getApiErrorMessage(error))
  }

  function reportSuccess(message: string) {
    setActionError('')
    setActionNotice(message)
  }

  const createOrganizationMutation = useMutation({
    mutationFn: createOrganization,
    onSuccess: async () => {
      setOrganizationName('')
      reportSuccess('Organization created.')
      await queryClient.invalidateQueries({ queryKey: ['my-organizations'] })
    },
    onError: reportError,
  })

  const createElectionMutation = useMutation({
    mutationFn: (payload: Parameters<typeof createElection>[1]) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return createElection(activeOrganizationId, payload)
    },
    onSuccess: async () => {
      setElectionTitle('')
      setElectionDescription('')
      setElectionInstructions('')
      setStartTime('')
      setEndTime('')
      reportSuccess('Election created as a draft.')
      await queryClient.invalidateQueries({ queryKey: ['elections', activeOrganizationId] })
    },
    onError: reportError,
  })

  const addCandidateMutation = useMutation({
    mutationFn: (name: string) => addCandidate(activeElectionId, name),
    onSuccess: async () => {
      setCandidateName('')
      reportSuccess('Candidate added.')
      await queryClient.invalidateQueries({ queryKey: ['candidates', activeElectionId] })
    },
    onError: reportError,
  })

  const addMemberMutation = useMutation({
    mutationFn: (payload: { user_id: string; role: OrganizationRole }) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return addOrganizationMember(activeOrganizationId, payload)
    },
    onSuccess: () => {
      setMemberId('')
      reportSuccess('Organization membership saved.')
    },
    onError: reportError,
  })

  const assignManagerMutation = useMutation({
    mutationFn: (userId: string) => assignElectionManager(activeElectionId, userId),
    onSuccess: () => {
      setManagerId('')
      reportSuccess('Election manager assigned.')
    },
    onError: reportError,
  })

  const assignVoterMutation = useMutation({
    mutationFn: (userId: string) => assignVoter(activeElectionId, userId),
    onSuccess: () => {
      setVoterId('')
      reportSuccess('Voter eligibility assigned.')
    },
    onError: reportError,
  })

  const lifecycleMutation = useMutation({
    mutationFn: (action: 'schedule' | 'close') =>
      updateElectionStatus(activeElectionId, action),
    onSuccess: async (_, action) => {
      reportSuccess(action === 'schedule' ? 'Election scheduled.' : 'Election closed.')
      await queryClient.invalidateQueries({ queryKey: ['elections', activeOrganizationId] })
      await queryClient.invalidateQueries({ queryKey: ['turnout', activeElectionId] })
    },
    onError: reportError,
  })

  const publishMutation = useMutation({
    mutationFn: () => updateElectionStatus(activeElectionId, 'publish'),
    onSuccess: async () => {
      reportSuccess('Results published.')
      await queryClient.invalidateQueries({ queryKey: ['elections', activeOrganizationId] })
      await queryClient.invalidateQueries({ queryKey: ['results', activeElectionId] })
    },
    onError: reportError,
  })

  const voteMutation = useMutation({
    mutationFn: (candidateId: string) => {
      if (!idempotencyKey.current) idempotencyKey.current = window.crypto.randomUUID()
      return castVote(activeElectionId, candidateId, idempotencyKey.current)
    },
    onSuccess: async (receipt) => {
      setReceiptId(receipt.receipt_id)
      setVoteLocked(true)
      reportSuccess('Your ballot was accepted. This receipt does not reveal your selection.')
      await queryClient.invalidateQueries({ queryKey: ['eligibility', activeElectionId] })
      await queryClient.invalidateQueries({ queryKey: ['turnout', activeElectionId] })
    },
    onError: (error) => {
      setVoteLocked(true)
      reportError(error)
    },
  })

  function submitOrganization(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    createOrganizationMutation.mutate({
      name: organizationName.trim(),
      timezone: organizationTimezone,
    })
  }

  function submitElection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      createElectionMutation.mutate({
        title: electionTitle.trim(),
        description: electionDescription.trim() || null,
        instructions: electionInstructions.trim() || null,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
        starts_at: new Date(startTime).toISOString(),
        ends_at: new Date(endTime).toISOString(),
      })
    } catch (error) {
      reportError(error)
    }
  }

  function submitVote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!candidateSelection || !voteConfirmed) return
    voteMutation.mutate(candidateSelection)
  }

  async function signOut() {
    const { error } = await supabase?.auth.signOut() ?? { error: null }
    if (error) {
      reportError(error)
      return
    }
    setAccessToken(null)
    await queryClient.cancelQueries()
    queryClient.clear()
    onSignOut()
  }

  const profile = profileQuery.data
  const canManageElection = electionAccessQuery.data?.can_manage === true && election !== undefined

  function resetBallotState() {
    setCandidateSelection('')
    setVoteConfirmed(false)
    setVoteLocked(false)
    setReceiptId('')
    idempotencyKey.current = null
    voteMutation.reset()
  }

  return (
    <div className="workspace-shell">
      <header className="workspace-topbar">
        <a className="brand" href="#workspace" aria-label="Ballot workspace">
          <span className="brand-mark"><Vote size={18} /></span>
          <span>ballot<span className="brand-period">.</span></span>
        </a>
        <div className="workspace-user">
          <span className="workspace-user-email">{profile?.email ?? session.user.email}</span>
          <button className="quiet-button" type="button" onClick={() => void signOut()}>
            <LogOut size={15} /> Sign out
          </button>
        </div>
      </header>

      <main className="workspace-main" id="workspace">
        <div className="workspace-heading">
          <div>
            <span className="section-kicker">Your secure workspace</span>
            <h1>{profile?.display_name ? `Welcome, ${profile.display_name}` : 'Your elections'}</h1>
            <p>Access depends on your organization membership. The server verifies each action.</p>
          </div>
          <span className="workspace-trust"><ShieldCheck size={16} /> Protected by your organization</span>
        </div>

        {profileQuery.isError && (
          <div className="workspace-alert" role="alert">
            <CircleAlert size={18} /> {getApiErrorMessage(profileQuery.error)}
          </div>
        )}
        {actionError && <div className="workspace-alert" role="alert"><CircleAlert size={18} /> {actionError}</div>}
        {actionNotice && <div className="workspace-notice" role="status"><Check size={17} /> {actionNotice}</div>}

        {organizationsQuery.isLoading ? (
          <p className="workspace-loading" role="status">Loading your organizations…</p>
        ) : organizationsQuery.isError ? (
          <div className="workspace-alert" role="alert">
            <CircleAlert size={18} /> {getApiErrorMessage(organizationsQuery.error)}
          </div>
        ) : (
          <div className="workspace-grid">
            <aside className="workspace-sidebar">
              <section className="workspace-card">
                <div className="card-heading">
                  <div><span className="section-kicker">Organization</span><h2>Your access</h2></div>
                </div>
                {organizations.length > 0 ? (
                  <>
                    <label className="field-label" htmlFor="organization-select">Select organization</label>
                    <select
                      id="organization-select"
                      value={activeOrganizationId}
                      onChange={(event) => {
                        setOrganizationId(event.target.value)
                        setElectionId('')
                        resetBallotState()
                      }}
                    >
                      {organizations.map((item) => (
                        <option key={item.id} value={item.id}>{item.name}</option>
                      ))}
                    </select>
                    {organization && (
                      <div className="access-chip">
                        <span className="access-dot" />
                        {organization.role.replace('_', ' ')}
                        <span>{organization.timezone}</span>
                      </div>
                    )}
                  </>
                ) : (
                  <p className="empty-copy">
                    No active organization membership is linked to this account yet.
                  </p>
                )}
              </section>

              {profile?.is_platform_admin && (
                <section className="workspace-card">
                  <div className="card-heading"><div><span className="section-kicker">Provisioning</span><h2>New organization</h2></div></div>
                  <form className="stack-form" onSubmit={submitOrganization}>
                    <label>Organization name
                      <input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} minLength={2} maxLength={120} required />
                    </label>
                    <label>Time zone
                      <input value={organizationTimezone} onChange={(event) => setOrganizationTimezone(event.target.value)} required />
                    </label>
                    <button className="button button-primary" disabled={createOrganizationMutation.isPending}>
                      <Plus size={15} /> Create organization
                    </button>
                  </form>
                </section>
              )}

              {isOrganizationAdmin && organization && (
                <section className="workspace-card">
                  <div className="card-heading"><div><span className="section-kicker">Membership</span><h2>Add a person</h2></div></div>
                  <p className="muted-copy">Use the person's Supabase user UUID. They must have signed in once so their profile exists.</p>
                  <form className="stack-form" onSubmit={(event) => {
                    event.preventDefault()
                    addMemberMutation.mutate({ user_id: memberId.trim(), role: memberRole })
                  }}>
                    <label>User UUID
                      <input value={memberId} onChange={(event) => setMemberId(event.target.value)} placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" required />
                    </label>
                    <label>Organization role
                      <select value={memberRole} onChange={(event) => setMemberRole(event.target.value as OrganizationRole)}>
                        <option value="voter">Voter</option>
                        <option value="election_manager">Election manager</option>
                        <option value="auditor">Auditor</option>
                      </select>
                    </label>
                    <button className="button button-secondary" disabled={addMemberMutation.isPending}>Add membership</button>
                  </form>
                </section>
              )}
            </aside>

            <section className="workspace-content">
              <section className="workspace-card elections-card">
                <div className="card-heading">
                  <div><span className="section-kicker">Election overview</span><h2>Elections</h2></div>
                  {electionAccessQuery.data?.can_manage && <span className="role-label">Management access</span>}
                </div>
                {!organization ? (
                  <p className="empty-copy">
                    Ask an organization administrator to add you. Platform administrators can create an organization from the panel.
                  </p>
                ) : electionsQuery.isLoading ? (
                  <p className="workspace-loading" role="status">Loading elections…</p>
                ) : electionsQuery.isError ? (
                  <p className="form-error" role="alert">{getApiErrorMessage(electionsQuery.error)}</p>
                ) : elections.length === 0 ? (
                  <p className="empty-copy">There are no elections here yet.</p>
                ) : (
                  <div className="election-list">
                    {elections.map((item) => (
                      <button
                        key={item.id}
                        className={item.id === activeElectionId ? 'election-row election-row-selected' : 'election-row'}
                        type="button"
                        onClick={() => {
                          setElectionId(item.id)
                          resetBallotState()
                        }}
                      >
                        <span className={`status-pill status-${item.status}`}>{item.status.replace('_', ' ')}</span>
                        <span className="election-row-copy"><strong>{item.title}</strong><small>{formatDate(item.starts_at)} – {formatDate(item.ends_at)}</small></span>
                        <ArrowRight size={16} />
                      </button>
                    ))}
                  </div>
                )}
              </section>

              {isOrganizationAdmin && organization && (
                <section className="workspace-card">
                  <div className="card-heading"><div><span className="section-kicker">Election setup</span><h2>Create a draft</h2></div></div>
                  <form className="election-form" onSubmit={submitElection}>
                    <label>Election title
                      <input value={electionTitle} onChange={(event) => setElectionTitle(event.target.value)} minLength={3} maxLength={160} required />
                    </label>
                    <label>Description
                      <textarea value={electionDescription} onChange={(event) => setElectionDescription(event.target.value)} maxLength={5000} rows={2} />
                    </label>
                    <label>Voter instructions
                      <textarea value={electionInstructions} onChange={(event) => setElectionInstructions(event.target.value)} maxLength={5000} rows={2} />
                    </label>
                    <div className="time-fields">
                      <label>Starts
                        <input type="datetime-local" value={startTime} onChange={(event) => setStartTime(event.target.value)} required />
                      </label>
                      <label>Ends
                        <input type="datetime-local" value={endTime} onChange={(event) => setEndTime(event.target.value)} required />
                      </label>
                    </div>
                    <p className="muted-copy">Times use your browser's local time zone.</p>
                    <button className="button button-primary" disabled={createElectionMutation.isPending}>
                      <Plus size={15} /> Create election
                    </button>
                  </form>
                </section>
              )}

              {election && (
                <section className="workspace-card election-detail">
                  <div className="card-heading">
                    <div><span className="section-kicker">Selected election</span><h2>{election.title}</h2></div>
                    <span className={`status-pill status-${election.status}`}>{election.status.replace('_', ' ')}</span>
                  </div>
                  {election.description && <p className="election-description">{election.description}</p>}
                  {election.instructions && <div className="instructions-box"><strong>Voter instructions</strong><p>{election.instructions}</p></div>}
                  <p className="election-dates">{formatDate(election.starts_at)} – {formatDate(election.ends_at)} · {election.timezone}</p>
                  {electionAccessQuery.isLoading && (
                    <p className="workspace-loading" role="status">Checking election access…</p>
                  )}
                  {electionAccessQuery.isError && (
                    <p className="form-error" role="alert">{getApiErrorMessage(electionAccessQuery.error)}</p>
                  )}

                  {canManageElection && (
                    <div className="management-panel">
                      <div className="management-actions">
                        {election.status === 'draft' && (
                          <button className="button button-secondary" type="button" disabled={lifecycleMutation.isPending} onClick={() => lifecycleMutation.mutate('schedule')}>Schedule election</button>
                        )}
                        {election.status === 'active' && (
                          <button className="button button-secondary" type="button" disabled={lifecycleMutation.isPending} onClick={() => lifecycleMutation.mutate('close')}>Close election</button>
                        )}
                        {election.status === 'closed' && (
                          <button className="button button-primary" type="button" disabled={publishMutation.isPending} onClick={() => publishMutation.mutate()}>Publish results</button>
                        )}
                      </div>
                      <div className="management-grid">
                        <form className="stack-form" onSubmit={(event) => {
                          event.preventDefault()
                          addCandidateMutation.mutate(candidateName.trim())
                        }}>
                          <label>Add candidate
                            <input value={candidateName} onChange={(event) => setCandidateName(event.target.value)} maxLength={120} required disabled={!['draft', 'scheduled'].includes(election.status)} />
                          </label>
                          <button className="button button-secondary" disabled={addCandidateMutation.isPending || !['draft', 'scheduled'].includes(election.status)}>Add candidate</button>
                        </form>
                        <form className="stack-form" onSubmit={(event) => {
                          event.preventDefault()
                          assignVoterMutation.mutate(voterId.trim())
                        }}>
                          <label>Assign eligible voter UUID
                            <input value={voterId} onChange={(event) => setVoterId(event.target.value)} required disabled={!['draft', 'scheduled'].includes(election.status)} />
                          </label>
                          <button className="button button-secondary" disabled={assignVoterMutation.isPending || !['draft', 'scheduled'].includes(election.status)}>Assign voter</button>
                        </form>
                        {organization?.role === 'org_admin' && (
                          <form className="stack-form" onSubmit={(event) => {
                            event.preventDefault()
                            assignManagerMutation.mutate(managerId.trim())
                          }}>
                            <label>Assign manager UUID
                              <input value={managerId} onChange={(event) => setManagerId(event.target.value)} required disabled={!['draft', 'scheduled'].includes(election.status)} />
                            </label>
                            <button className="button button-secondary" disabled={assignManagerMutation.isPending || !['draft', 'scheduled'].includes(election.status)}>Assign manager</button>
                          </form>
                        )}
                      </div>
                      {candidatesQuery.data && (
                        <p className="muted-copy">Active candidates: {candidatesQuery.data.length}</p>
                      )}
                      {turnoutQuery.data && (
                        <div className="turnout-summary">
                          <span><strong>{turnoutQuery.data.participants}</strong> participants</span>
                          <span><strong>{turnoutQuery.data.percentage}%</strong> turnout</span>
                        </div>
                      )}
                      {turnoutQuery.isError && (
                        <p className="form-error" role="alert">{getApiErrorMessage(turnoutQuery.error)}</p>
                      )}
                    </div>
                  )}

                  {electionAccessQuery.data?.can_view_turnout && !canManageElection && (
                    <section className="turnout-summary" aria-label="Election turnout">
                      {turnoutQuery.isLoading ? (
                        <p className="workspace-loading" role="status">Loading turnout…</p>
                      ) : turnoutQuery.isError ? (
                        <p className="form-error" role="alert">{getApiErrorMessage(turnoutQuery.error)}</p>
                      ) : turnoutQuery.data ? (
                        <>
                          <span><strong>{turnoutQuery.data.participants}</strong> participants</span>
                          <span><strong>{turnoutQuery.data.percentage}%</strong> turnout</span>
                        </>
                      ) : null}
                    </section>
                  )}

                  {organization?.role === 'voter' && (
                    <div className="voter-panel">
                      {eligibilityQuery.isLoading ? (
                        <p className="workspace-loading" role="status">Checking your eligibility…</p>
                      ) : eligibilityQuery.isError ? (
                        <p className="form-error" role="alert">{getApiErrorMessage(eligibilityQuery.error)}</p>
                      ) : eligibilityQuery.data?.has_participated ? (
                        <p className="voter-state"><Check size={17} /> Our records show that a ballot was accepted for this election.</p>
                      ) : !eligibilityQuery.data?.eligible ? (
                        <p className="voter-state">You are not currently eligible for this election.</p>
                      ) : election.status === 'scheduled' ? (
                        <p className="voter-state">You are eligible. Voting opens at the scheduled start time.</p>
                      ) : election.status !== 'active' ? (
                        <p className="voter-state">Voting is not currently open.</p>
                      ) : ballotQuery.isError ? (
                        <p className="form-error" role="alert">{getApiErrorMessage(ballotQuery.error)}</p>
                      ) : ballotQuery.isLoading ? (
                        <p className="workspace-loading" role="status">Loading your ballot…</p>
                      ) : (
                        <form className="ballot-form" onSubmit={submitVote}>
                          <h3>Your ballot</h3>
                          <p>Choose one candidate. Your receipt will not show your choice.</p>
                          {(ballotQuery.data ?? []).map((candidate) => (
                            <label className="candidate-option" key={candidate.id}>
                              <input
                                type="radio"
                                name="candidate"
                                value={candidate.id}
                                checked={candidateSelection === candidate.id}
                                onChange={() => setCandidateSelection(candidate.id)}
                                disabled={voteLocked || voteMutation.isPending}
                              />
                              <span><strong>{candidate.name}</strong>{candidate.affiliation && <small>{candidate.affiliation}</small>}{candidate.biography && <small>{candidate.biography}</small>}</span>
                            </label>
                          ))}
                          {(ballotQuery.data ?? []).length === 0 && <p className="empty-copy">No active candidates are available.</p>}
                          {!receiptId && (
                            <>
                              <label className="confirm-vote">
                                <input type="checkbox" checked={voteConfirmed} onChange={(event) => setVoteConfirmed(event.target.checked)} disabled={voteLocked || voteMutation.isPending} />
                                <span>I confirm this is my intended selection. A submitted ballot cannot be changed.</span>
                              </label>
                              <button className="button button-primary" disabled={!candidateSelection || !voteConfirmed || voteMutation.isPending || voteLocked || !(ballotQuery.data?.length)}>
                                {voteMutation.isPending ? 'Submitting securely…' : 'Submit ballot'}
                              </button>
                            </>
                          )}
                          {receiptId && <p className="receipt-box" role="status"><Check size={17} /> Receipt ID: <code>{receiptId}</code></p>}
                          {voteMutation.isError && <button className="button button-secondary" type="button" onClick={() => voteMutation.mutate(candidateSelection)}>Retry the same submission</button>}
                        </form>
                      )}
                    </div>
                  )}

                  {resultsQuery.data && (
                    <section className="results-panel" aria-label="Published results">
                      <div className="card-heading"><div><span className="section-kicker">Published results · version {resultsQuery.data.version}</span><h3>Final count</h3></div></div>
                      <div className="result-list">
                        {resultsQuery.data.candidate_totals.map((result) => (
                          <div className="result-row" key={result.candidate_id}>
                            <span>{result.candidate_name}</span>
                            <strong>{result.votes}</strong>
                          </div>
                        ))}
                      </div>
                      <div className="result-foot">
                        <span>{resultsQuery.data.valid_ballots} ballots</span>
                        <span>{resultsQuery.data.turnout_percentage}% turnout</span>
                        <span>Published {formatDate(resultsQuery.data.published_at)}</span>
                      </div>
                    </section>
                  )}

                  {candidatesQuery.data && candidatesQuery.data.length > 0 && organization?.role !== 'voter' && (
                    <div className="candidate-preview">
                      <h3>Candidates</h3>
                      {candidatesQuery.data.map((candidate) => (
                        <span className="candidate-tag" key={candidate.id}>{candidate.name}</span>
                      ))}
                    </div>
                  )}
                  <a className="back-link" href="#workspace"><ArrowLeft size={14} /> Back to your workspace</a>
                </section>
              )}

              {!election && organization && elections.length > 0 && (
                <button className="button button-secondary" type="button" onClick={() => {
                  setElectionId(elections[0].id)
                  resetBallotState()
                }}>
                  Open the latest election <ArrowRight size={15} />
                </button>
              )}
            </section>
          </div>
        )}
        <p className="workspace-disclaimer">Identity and ballot records are stored separately, but this design does not provide cryptographic anonymity.</p>
      </main>
    </div>
  )
}

export default Workspace
