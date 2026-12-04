import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleAlert,
  Download,
  LogOut,
  Plus,
  Printer,
  ShieldCheck,
  Trash2,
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
  deleteCandidate,
  deleteElection,
  getAiStatus,
  getApiErrorMessage,
  getBallot,
  getCandidates,
  getElections,
  getElectionAccess,
  getElectionVoters,
  getEligibility,
  getMyOrganizations,
  getOrganizationMembers,
  getProfile,
  getResults,
  getTurnout,
  removeOrganizationMember,
  removeVoter,
  setAccessToken,
  updateCandidate,
  updateElection,
  updateOrganization,
  updateOrganizationMemberRole,
  updateElectionStatus,
  updateProfile,
  type Candidate,
  type CandidateUpdatePayload,
  type Election,
  type ElectionUpdatePayload,
  type OrganizationRole,
  type ResultSnapshot,
} from '../services/api'
import { supabase } from '../services/auth'
import AdminAiDraftPanel from './AdminAiDraftPanel'
import AiAssistantWidget from './AiAssistantWidget'
import CsvVoterImport from './CsvVoterImport'
import NotificationCenter from './NotificationCenter'
import OrganizationAuditViewer from './OrganizationAuditViewer'
import './Workspace.css'

interface WorkspaceProps {
  session: Session
  onSignOut: () => void
}

const organizationRoles: { value: OrganizationRole; label: string }[] = [
  { value: 'org_admin', label: 'Organization administrator' },
  { value: 'election_manager', label: 'Election manager' },
  { value: 'auditor', label: 'Auditor' },
  { value: 'voter', label: 'Voter' },
]

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function escapeCsvCell(value: string | number) {
  const text = String(value)
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`
  }
  return text
}

function downloadResultsReportCsv(election: Election, results: ResultSnapshot) {
  const lines = [
    ['Election Title', election.title],
    ['Election ID', election.id],
    ['Result Version', results.version],
    ['Published At (UTC)', results.published_at],
    ['Eligible Voters', results.eligible_voters],
    ['Valid Ballots', results.valid_ballots],
    ['Turnout (%)', results.turnout_percentage],
    ['Tied Candidate IDs', results.tied_candidate_ids.join('; ') || 'None'],
    [],
    ['Candidate ID', 'Candidate Name', 'Votes', 'Share (%)', 'Outcome'],
  ]
  const highest = Math.max(...results.candidate_totals.map((item) => item.votes), 0)
  for (const row of results.candidate_totals) {
    const share = results.valid_ballots > 0 ? ((row.votes / results.valid_ballots) * 100).toFixed(2) : '0.00'
    const isTied = results.tied_candidate_ids.includes(row.candidate_id)
    const outcome = highest === 0
      ? 'No votes'
      : isTied && results.tied_candidate_ids.length > 1
        ? 'Tied'
        : row.votes === highest
          ? 'Leading / Winner'
          : 'Runner-up'
    lines.push([row.candidate_id, row.candidate_name, row.votes, share, outcome])
  }
  const csv = lines.map((row) => row.map(escapeCsvCell).join(',')).join('\r\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `election-results-${election.id.slice(0, 8)}-v${results.version}.csv`
  document.body.append(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function ProfileDisplayNameForm({
  currentName,
  isPending,
  onSave,
}: {
  currentName: string | null
  isPending: boolean
  onSave: (displayName: string | null) => void
}) {
  const [value, setValue] = useState(currentName ?? '')

  return (
    <form
      className="profile-inline-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSave(value.trim() || null)
      }}
    >
      <label>
        Display name
        <input
          value={value}
          onChange={(event) => setValue(event.target.value)}
          maxLength={120}
          placeholder="Your name"
        />
      </label>
      <button className="button button-secondary" disabled={isPending}>
        Save name
      </button>
    </form>
  )
}

function OrganizationDetailsForm({
  name,
  timezone,
  isPending,
  onSave,
}: {
  name: string
  timezone: string
  isPending: boolean
  onSave: (details: { name: string; timezone: string }) => void
}) {
  const [editedName, setEditedName] = useState(name)
  const [editedTimezone, setEditedTimezone] = useState(timezone)

  return (
    <form
      className="stack-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSave({ name: editedName.trim(), timezone: editedTimezone.trim() })
      }}
    >
      <label>Edit organization name
        <input value={editedName} onChange={(event) => setEditedName(event.target.value)} minLength={2} maxLength={120} required />
      </label>
      <label>Edit time zone
        <input value={editedTimezone} onChange={(event) => setEditedTimezone(event.target.value)} maxLength={64} required />
      </label>
      <button className="button button-secondary" disabled={isPending}>
        Save organization
      </button>
    </form>
  )
}

function localDateTime(value: string) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16)
}

function ElectionDetailsForm({
  election,
  isPending,
  onSave,
}: {
  election: Election
  isPending: boolean
  onSave: (details: ElectionUpdatePayload) => void
}) {
  const [title, setTitle] = useState(election.title)
  const [description, setDescription] = useState(election.description ?? '')
  const [instructions, setInstructions] = useState(election.instructions ?? '')
  const [timezone, setTimezone] = useState(election.timezone)
  const [startsAt, setStartsAt] = useState(localDateTime(election.starts_at))
  const [endsAt, setEndsAt] = useState(localDateTime(election.ends_at))
  const [timeError, setTimeError] = useState('')

  return (
    <form
      className="election-form"
      onSubmit={(event) => {
        event.preventDefault()
        const parsedStart = Date.parse(startsAt)
        const parsedEnd = Date.parse(endsAt)
        if (Number.isNaN(parsedStart) || Number.isNaN(parsedEnd)) {
          setTimeError('Enter valid start and end dates.')
          return
        }
        setTimeError('')
        onSave({
          title: title.trim(),
          description: description.trim() || null,
          instructions: instructions.trim() || null,
          timezone: timezone.trim(),
          starts_at: new Date(parsedStart).toISOString(),
          ends_at: new Date(parsedEnd).toISOString(),
        })
      }}
    >
      <label>Edit election title
        <input value={title} onChange={(event) => setTitle(event.target.value)} minLength={3} maxLength={160} required />
      </label>
      <label>Description
        <textarea value={description} onChange={(event) => setDescription(event.target.value)} maxLength={5000} rows={2} />
      </label>
      <label>Voter instructions
        <textarea value={instructions} onChange={(event) => setInstructions(event.target.value)} maxLength={5000} rows={2} />
      </label>
      <label>Time zone
        <input value={timezone} onChange={(event) => setTimezone(event.target.value)} maxLength={64} required />
      </label>
      <div className="time-fields">
        <label>Starts
          <input type="datetime-local" value={startsAt} onChange={(event) => setStartsAt(event.target.value)} required />
        </label>
        <label>Ends
          <input type="datetime-local" value={endsAt} onChange={(event) => setEndsAt(event.target.value)} required />
        </label>
      </div>
      {timeError && <p className="form-error" role="alert">{timeError}</p>}
      <button className="button button-secondary" disabled={isPending}>
        Save election
      </button>
    </form>
  )
}

function CandidateDetailsForm({
  candidate,
  canEdit,
  isPending,
  onSave,
  onDelete,
}: {
  candidate: Candidate
  canEdit: boolean
  isPending: boolean
  onSave: (details: CandidateUpdatePayload) => void
  onDelete?: () => void
}) {
  const [name, setName] = useState(candidate.name)
  const [biography, setBiography] = useState(candidate.biography ?? '')
  const [affiliation, setAffiliation] = useState(candidate.affiliation ?? '')
  const [isActive, setIsActive] = useState(candidate.is_active)

  return (
    <form
      className="candidate-management-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSave({
          name: name.trim(),
          biography: biography.trim() || null,
          affiliation: affiliation.trim() || null,
          is_active: isActive,
        })
      }}
    >
      <label>Candidate name
        <input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required disabled={!canEdit} />
      </label>
      <label>Candidate biography
        <textarea value={biography} onChange={(event) => setBiography(event.target.value)} maxLength={5000} rows={2} disabled={!canEdit} />
      </label>
      <label>Candidate affiliation
        <input value={affiliation} onChange={(event) => setAffiliation(event.target.value)} maxLength={120} disabled={!canEdit} />
      </label>
      <label className="candidate-active-toggle">
        <input type="checkbox" checked={isActive} onChange={(event) => setIsActive(event.target.checked)} disabled={!canEdit} />
        Active on ballot
      </label>
      <div className="candidate-form-actions">
        <button className="button button-secondary" disabled={!canEdit || isPending}>
          Save candidate
        </button>
        {canEdit && onDelete && (
          <button
            className="button button-secondary member-remove"
            type="button"
            disabled={isPending}
            onClick={() => {
              if (window.confirm(`Delete candidate "${candidate.name}"?`)) {
                onDelete()
              }
            }}
          >
            <Trash2 size={13} /> Delete candidate
          </button>
        )}
      </div>
    </form>
  )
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
  const [candidateAffiliation, setCandidateAffiliation] = useState('')
  const [memberId, setMemberId] = useState('')
  const [memberRole, setMemberRole] = useState<OrganizationRole>('voter')
  const [managerId, setManagerId] = useState('')
  const [voterId, setVoterId] = useState('')
  const [electionFilter, setElectionFilter] = useState<'all' | 'active' | 'upcoming' | 'completed'>('all')
  const [candidateSelection, setCandidateSelection] = useState('')
  const [voteConfirmed, setVoteConfirmed] = useState(false)
  const [voteLocked, setVoteLocked] = useState(false)
  const [receiptId, setReceiptId] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  const [nowMs, setNowMs] = useState(() => Date.now())
  const idempotencyKey = useRef<string | null>(null)

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000)
    return () => window.clearInterval(timer)
  }, [])

  const profileQuery = useQuery({ queryKey: ['profile'], queryFn: getProfile })
  const aiStatusQuery = useQuery({
    queryKey: ['ai-status'],
    queryFn: getAiStatus,
    retry: false,
  })
  const organizationsQuery = useQuery({
    queryKey: ['my-organizations'],
    queryFn: getMyOrganizations,
  })
  const organizations = useMemo(() => organizationsQuery.data ?? [], [organizationsQuery.data])
  const organization =
    organizations.find((item) => item.id === organizationId) ?? organizations[0]
  const activeOrganizationId = organization?.id ?? ''
  const isOrganizationAdmin = organization?.role === 'org_admin'

  const organizationMembersQuery = useQuery({
    queryKey: ['organization-members', activeOrganizationId],
    queryFn: () => getOrganizationMembers(activeOrganizationId),
    enabled: Boolean(activeOrganizationId) && isOrganizationAdmin,
  })

  const electionsQuery = useQuery({
    queryKey: ['elections', activeOrganizationId],
    queryFn: () => getElections(activeOrganizationId),
    enabled: Boolean(activeOrganizationId),
  })
  const elections = useMemo(() => electionsQuery.data ?? [], [electionsQuery.data])
  const filteredElections = useMemo(() => {
    if (electionFilter === 'active') {
      return elections.filter((item) => item.status === 'active')
    }
    if (electionFilter === 'upcoming') {
      return elections.filter((item) => ['draft', 'scheduled'].includes(item.status))
    }
    if (electionFilter === 'completed') {
      return elections.filter((item) =>
        ['closed', 'results_published', 'cancelled'].includes(item.status),
      )
    }
    return elections
  }, [electionFilter, elections])
  const election =
    elections.find((item) => item.id === electionId) ??
    filteredElections[0] ??
    elections[0]
  const activeElectionId = election?.id ?? ''
  const electionStartsInPast =
    election !== undefined && Date.parse(election.starts_at) <= nowMs
  const electionConfigurable =
    election !== undefined &&
    (election.status === 'draft' || (election.status === 'scheduled' && !electionStartsInPast))

  const electionAccessQuery = useQuery({
    queryKey: ['election-access', activeElectionId],
    queryFn: () => getElectionAccess(activeElectionId),
    enabled: Boolean(activeElectionId),
  })
  const candidatesQuery = useQuery({
    queryKey: ['candidates', activeElectionId, electionAccessQuery.data?.can_manage === true],
    queryFn: () => getCandidates(activeElectionId, electionAccessQuery.data?.can_manage === true),
    enabled: Boolean(activeElectionId),
  })
  const electionVotersQuery = useQuery({
    queryKey: ['election-voters', activeElectionId],
    queryFn: () => getElectionVoters(activeElectionId),
    enabled: Boolean(activeElectionId) && electionAccessQuery.data?.can_view_turnout === true,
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
    refetchInterval: election?.status === 'active' ? 15_000 : false,
  })

  function reportError(error: unknown) {
    setActionNotice('')
    setActionError(getApiErrorMessage(error))
  }

  function reportSuccess(message: string) {
    setActionError('')
    setActionNotice(message)
  }

  const updateProfileMutation = useMutation({
    mutationFn: (displayName: string | null) => updateProfile(displayName),
    onSuccess: async () => {
      reportSuccess('Profile name updated.')
      await queryClient.invalidateQueries({ queryKey: ['profile'] })
    },
    onError: reportError,
  })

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

  const updateElectionMutation = useMutation({
    mutationFn: (payload: ElectionUpdatePayload) => {
      if (!activeElectionId) throw new Error('Choose an election first.')
      return updateElection(activeElectionId, payload)
    },
    onSuccess: async () => {
      reportSuccess('Election details updated.')
      await queryClient.invalidateQueries({ queryKey: ['elections', activeOrganizationId] })
    },
    onError: reportError,
  })

  const deleteElectionMutation = useMutation({
    mutationFn: (id: string) => deleteElection(id),
    onSuccess: async () => {
      setElectionId('')
      resetBallotState()
      reportSuccess('Draft election deleted.')
      await queryClient.invalidateQueries({ queryKey: ['elections', activeOrganizationId] })
    },
    onError: reportError,
  })

  const addCandidateMutation = useMutation({
    mutationFn: ({ name, affiliation }: { name: string; affiliation?: string | null }) =>
      addCandidate(activeElectionId, name, affiliation ? { affiliation } : undefined),
    onSuccess: async () => {
      setCandidateName('')
      setCandidateAffiliation('')
      reportSuccess('Candidate added.')
      await queryClient.invalidateQueries({ queryKey: ['candidates', activeElectionId] })
    },
    onError: reportError,
  })

  const updateCandidateMutation = useMutation({
    mutationFn: ({
      candidateId,
      payload,
    }: {
      candidateId: string
      payload: CandidateUpdatePayload
    }) => updateCandidate(activeElectionId, candidateId, payload),
    onSuccess: async () => {
      reportSuccess('Candidate details updated.')
      await queryClient.invalidateQueries({ queryKey: ['candidates', activeElectionId] })
    },
    onError: reportError,
  })

  const deleteCandidateMutation = useMutation({
    mutationFn: (candidateId: string) => deleteCandidate(activeElectionId, candidateId),
    onSuccess: async () => {
      reportSuccess('Candidate deleted.')
      await queryClient.invalidateQueries({ queryKey: ['candidates', activeElectionId] })
    },
    onError: reportError,
  })

  const addMemberMutation = useMutation({
    mutationFn: (payload: { user_id?: string; email?: string; role: OrganizationRole }) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return addOrganizationMember(activeOrganizationId, payload)
    },
    onSuccess: async () => {
      setMemberId('')
      reportSuccess('Organization membership saved.')
      await queryClient.invalidateQueries({
        queryKey: ['organization-members', activeOrganizationId],
      })
    },
    onError: reportError,
  })

  const updateOrganizationMutation = useMutation({
    mutationFn: (payload: { name: string; timezone: string }) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return updateOrganization(activeOrganizationId, payload)
    },
    onSuccess: async () => {
      reportSuccess('Organization details updated.')
      await queryClient.invalidateQueries({ queryKey: ['my-organizations'] })
    },
    onError: reportError,
  })

  const updateMemberRoleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: OrganizationRole }) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return updateOrganizationMemberRole(activeOrganizationId, userId, role)
    },
    onSuccess: async () => {
      reportSuccess('Organization role updated.')
      await queryClient.invalidateQueries({
        queryKey: ['organization-members', activeOrganizationId],
      })
      await queryClient.invalidateQueries({ queryKey: ['my-organizations'] })
    },
    onError: reportError,
  })

  const removeMemberMutation = useMutation({
    mutationFn: (userId: string) => {
      if (!activeOrganizationId) throw new Error('Choose an organization first.')
      return removeOrganizationMember(activeOrganizationId, userId)
    },
    onSuccess: async () => {
      reportSuccess('Organization membership removed.')
      await queryClient.invalidateQueries({
        queryKey: ['organization-members', activeOrganizationId],
      })
      await queryClient.invalidateQueries({ queryKey: ['my-organizations'] })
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
    onSuccess: async () => {
      setVoterId('')
      reportSuccess('Voter eligibility assigned.')
      await queryClient.invalidateQueries({ queryKey: ['turnout', activeElectionId] })
      await queryClient.invalidateQueries({ queryKey: ['election-voters', activeElectionId] })
    },
    onError: reportError,
  })

  const removeVoterMutation = useMutation({
    mutationFn: (userId: string) => removeVoter(activeElectionId, userId),
    onSuccess: async () => {
      setVoterId('')
      reportSuccess('Voter eligibility removed.')
      await queryClient.invalidateQueries({ queryKey: ['turnout', activeElectionId] })
      await queryClient.invalidateQueries({ queryKey: ['election-voters', activeElectionId] })
    },
    onError: reportError,
  })

  const lifecycleMutation = useMutation({
    mutationFn: (action: 'schedule' | 'close' | 'cancel') =>
      updateElectionStatus(activeElectionId, action),
    onSuccess: async (_, action) => {
      reportSuccess(
        action === 'schedule'
          ? 'Election scheduled.'
          : action === 'close'
            ? 'Election closed.'
            : 'Election cancelled.',
      )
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
          <NotificationCenter
            recipientId={session.user.id}
            accessToken={session.access_token}
          />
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
                    {profile && (
                      <ProfileDisplayNameForm
                        key={profile.display_name ?? ''}
                        currentName={profile.display_name}
                        isPending={updateProfileMutation.isPending}
                        onSave={(displayName) => updateProfileMutation.mutate(displayName)}
                      />
                    )}
                  </>
                ) : (
                  <>
                    <p className="empty-copy">
                      No active organization membership is linked to this account yet.
                    </p>
                    {!profile?.is_platform_admin && (
                      <div className="configuration-note">
                        Ask an organization administrator to add you. If you are the trusted
                        operator setting up this instance, configure the API&apos;s
                        <code> PLATFORM_ADMIN_USER_ID</code> with this account ID and restart
                        the API. This does not grant administrator access by itself.
                        <p><strong>Your account ID:</strong> <code>{session.user.id}</code></p>
                      </div>
                    )}
                  </>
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
                  <div className="card-heading"><div><span className="section-kicker">Organization</span><h2>Edit details</h2></div></div>
                  <OrganizationDetailsForm
                    key={`${organization.id}:${organization.name}:${organization.timezone}`}
                    name={organization.name}
                    timezone={organization.timezone}
                    isPending={updateOrganizationMutation.isPending}
                    onSave={(details) => updateOrganizationMutation.mutate(details)}
                  />
                </section>
              )}

              {isOrganizationAdmin && organization && (
                <section className="workspace-card">
                  <div className="card-heading"><div><span className="section-kicker">Membership</span><h2>Manage people</h2></div></div>
                  <p className="muted-copy">Enter a signed-in user&apos;s email address or Supabase user UUID.</p>
                  <form className="stack-form" onSubmit={(event) => {
                    event.preventDefault()
                    const target = memberId.trim()
                    if (!target) return
                    const isEmail = target.includes('@')
                    addMemberMutation.mutate(
                      isEmail
                        ? { email: target, role: memberRole }
                        : { user_id: target, role: memberRole },
                    )
                  }}>
                    <label>Email or user UUID
                      <input value={memberId} onChange={(event) => setMemberId(event.target.value)} placeholder="voter@school.edu or user UUID" required />
                    </label>
                    <label>Organization role
                      <select value={memberRole} onChange={(event) => setMemberRole(event.target.value as OrganizationRole)}>
                        {organizationRoles.map((role) => (
                          <option key={role.value} value={role.value}>{role.label}</option>
                        ))}
                      </select>
                    </label>
                    <button className="button button-secondary" disabled={addMemberMutation.isPending}>Add membership</button>
                  </form>
                  <div className="member-directory">
                    <h3>Active members</h3>
                    {organizationMembersQuery.isLoading ? (
                      <p className="workspace-loading" role="status">Loading members…</p>
                    ) : organizationMembersQuery.isError ? (
                      <p className="form-error" role="alert">{getApiErrorMessage(organizationMembersQuery.error)}</p>
                    ) : organizationMembersQuery.data?.length ? (
                      <div className="member-list">
                        {organizationMembersQuery.data.map((member) => (
                          <div className="member-row" key={member.id}>
                            <div className="member-identity">
                              {(member.display_name || member.email) && (
                                <span className="member-name">{member.display_name ?? member.email}</span>
                              )}
                              {member.display_name && member.email && (
                                <span className="member-email">{member.email}</span>
                              )}
                              <code>{member.user_id}</code>
                            </div>
                            <select
                              aria-label={`Role for ${member.user_id}`}
                              value={member.role}
                              disabled={updateMemberRoleMutation.isPending}
                              onChange={(event) => {
                                const selectedRole = organizationRoles.find(
                                  (role) => role.value === event.target.value,
                                )
                                if (selectedRole) {
                                  updateMemberRoleMutation.mutate({
                                    userId: member.user_id,
                                    role: selectedRole.value,
                                  })
                                }
                              }}
                            >
                              {organizationRoles.map((role) => (
                                <option key={role.value} value={role.value}>{role.label}</option>
                              ))}
                            </select>
                            <button
                              className="button button-secondary member-remove"
                              type="button"
                              disabled={removeMemberMutation.isPending}
                              onClick={() => removeMemberMutation.mutate(member.user_id)}
                            >
                              Remove
                            </button>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="empty-copy">There are no active members.</p>
                    )}
                  </div>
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
                  <>
                    <div className="election-filter-bar" role="tablist" aria-label="Filter elections by status">
                      {(
                        [
                          { id: 'all', label: `All (${elections.length})` },
                          { id: 'active', label: `Active (${elections.filter((e) => e.status === 'active').length})` },
                          { id: 'upcoming', label: `Upcoming (${elections.filter((e) => ['draft', 'scheduled'].includes(e.status)).length})` },
                          { id: 'completed', label: `Completed (${elections.filter((e) => ['closed', 'results_published', 'cancelled'].includes(e.status)).length})` },
                        ] as const
                      ).map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          role="tab"
                          aria-selected={electionFilter === tab.id}
                          className={electionFilter === tab.id ? 'filter-chip filter-chip-active' : 'filter-chip'}
                          onClick={() => setElectionFilter(tab.id)}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>
                    {filteredElections.length === 0 ? (
                      <p className="empty-copy">No elections match this filter.</p>
                    ) : (
                      <div className="election-list">
                        {filteredElections.map((item) => (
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
                  </>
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
                        {['draft', 'scheduled'].includes(election.status) && (
                          <button
                            className="button button-secondary"
                            type="button"
                            disabled={lifecycleMutation.isPending}
                            onClick={() => {
                              if (window.confirm('Cancel this election? It cannot be reopened.')) {
                                lifecycleMutation.mutate('cancel')
                              }
                            }}
                          >
                            Cancel election
                          </button>
                        )}
                        {isOrganizationAdmin && election.status === 'draft' && (
                          <button
                            className="button button-secondary member-remove"
                            type="button"
                            disabled={deleteElectionMutation.isPending}
                            onClick={() => {
                              if (window.confirm('Delete this draft election permanently?')) {
                                deleteElectionMutation.mutate(election.id)
                              }
                            }}
                          >
                            <Trash2 size={14} /> Delete draft
                          </button>
                        )}
                        {election.status === 'closed' && (
                          <button className="button button-primary" type="button" disabled={publishMutation.isPending} onClick={() => publishMutation.mutate()}>Publish results</button>
                        )}
                        {election.status === 'scheduled' && (
                          <p className="muted-copy">Election opens automatically at the scheduled start time.</p>
                        )}
                      </div>
                      {election.status === 'draft' && electionStartsInPast && (
                        <p className="form-error" role="status">
                          Start time has passed. Update &ldquo;Starts&rdquo; to a future time before scheduling.
                        </p>
                      )}
                      {electionConfigurable && (
                        <section className="election-edit-panel">
                          <h3>Edit election details</h3>
                          <ElectionDetailsForm
                            key={`${election.id}:${election.title}:${election.starts_at}:${election.ends_at}`}
                            election={election}
                            isPending={updateElectionMutation.isPending}
                            onSave={(details) => updateElectionMutation.mutate(details)}
                          />
                        </section>
                      )}
                      <div className="management-grid">
                        <form className="stack-form" onSubmit={(event) => {
                          event.preventDefault()
                          addCandidateMutation.mutate({
                            name: candidateName.trim(),
                            affiliation: candidateAffiliation.trim() || null,
                          })
                        }}>
                          <label>Add candidate
                            <input value={candidateName} onChange={(event) => setCandidateName(event.target.value)} maxLength={120} required disabled={!electionConfigurable} />
                          </label>
                          <label>Affiliation (optional)
                            <input value={candidateAffiliation} onChange={(event) => setCandidateAffiliation(event.target.value)} maxLength={120} disabled={!electionConfigurable} placeholder="e.g. Science Club" />
                          </label>
                          <button className="button button-secondary" disabled={addCandidateMutation.isPending || !electionConfigurable}>Add candidate</button>
                        </form>
                        <form className="stack-form" onSubmit={(event) => {
                          event.preventDefault()
                          assignVoterMutation.mutate(voterId.trim())
                        }}>
                          <label>Assign eligible voter UUID
                            <input value={voterId} onChange={(event) => setVoterId(event.target.value)} required disabled={!electionConfigurable} />
                          </label>
                          {organizationMembersQuery.data && organizationMembersQuery.data.some((m) => m.role === 'voter') && (
                            <label>Or select organization voter
                              <select
                                value=""
                                disabled={!electionConfigurable}
                                onChange={(event) => {
                                  if (event.target.value) setVoterId(event.target.value)
                                }}
                              >
                                <option value="">Choose voter…</option>
                                {organizationMembersQuery.data
                                  .filter((m) => m.role === 'voter')
                                  .map((m) => (
                                    <option key={m.user_id} value={m.user_id}>
                                      {m.display_name || m.email || m.user_id}
                                    </option>
                                  ))}
                              </select>
                            </label>
                          )}
                          <div className="management-actions">
                            <button className="button button-secondary" disabled={assignVoterMutation.isPending || !electionConfigurable}>Assign voter</button>
                            <button
                              className="button button-secondary"
                              type="button"
                              disabled={removeVoterMutation.isPending || !electionConfigurable || !voterId.trim()}
                              onClick={() => removeVoterMutation.mutate(voterId.trim())}
                            >
                              Remove eligibility
                            </button>
                          </div>
                        </form>
                        {organization?.role === 'org_admin' && (
                          <form className="stack-form" onSubmit={(event) => {
                            event.preventDefault()
                            assignManagerMutation.mutate(managerId.trim())
                          }}>
                            <label>Assign manager UUID
                              <input value={managerId} onChange={(event) => setManagerId(event.target.value)} required disabled={!electionConfigurable} />
                            </label>
                            {organizationMembersQuery.data && organizationMembersQuery.data.some((m) => m.role === 'election_manager') && (
                              <label>Or select organization manager
                                <select
                                  value=""
                                  disabled={!electionConfigurable}
                                  onChange={(event) => {
                                    if (event.target.value) setManagerId(event.target.value)
                                  }}
                                >
                                  <option value="">Choose manager…</option>
                                  {organizationMembersQuery.data
                                    .filter((m) => m.role === 'election_manager')
                                    .map((m) => (
                                      <option key={m.user_id} value={m.user_id}>
                                        {m.display_name || m.email || m.user_id}
                                      </option>
                                    ))}
                                </select>
                              </label>
                            )}
                            <button className="button button-secondary" disabled={assignManagerMutation.isPending || !electionConfigurable}>Assign manager</button>
                          </form>
                        )}
                      </div>
                      <CsvVoterImport
                        electionId={activeElectionId}
                        disabled={!electionConfigurable}
                      />
                      {aiStatusQuery.data?.admin_drafting_enabled && (
                        <AdminAiDraftPanel electionId={activeElectionId} />
                      )}
                      {electionVotersQuery.data && (
                        <section className="voter-directory" aria-label="Eligible voters">
                          <h3>Eligible voters ({electionVotersQuery.data.length})</h3>
                          {electionVotersQuery.data.length === 0 ? (
                            <p className="muted-copy">No eligible voters assigned yet.</p>
                          ) : (
                            <div className="eligible-voter-list">
                              {electionVotersQuery.data.map((voter) => (
                                <div className="eligible-voter-row" key={voter.voter_id}>
                                  <span>
                                    <strong>{voter.display_name ?? voter.email ?? voter.voter_id}</strong>
                                    {voter.display_name && voter.email && <small>{voter.email}</small>}
                                    {!voter.email && !voter.display_name && <small>{voter.voter_id}</small>}
                                  </span>
                                  {electionConfigurable && (
                                    <button
                                      className="button button-secondary member-remove"
                                      type="button"
                                      disabled={removeVoterMutation.isPending}
                                      onClick={() => removeVoterMutation.mutate(voter.voter_id)}
                                    >
                                      Revoke
                                    </button>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}
                        </section>
                      )}
                        {canManageElection && candidatesQuery.data && (
                          <section className="candidate-management">
                            <h3>Manage candidates</h3>
                            {candidatesQuery.data.map((candidate) => (
                              <CandidateDetailsForm
                                key={`${candidate.id}:${candidate.name}:${candidate.affiliation ?? ''}:${candidate.biography ?? ''}:${candidate.is_active}`}
                                candidate={candidate}
                                canEdit={electionConfigurable}
                                isPending={updateCandidateMutation.isPending || deleteCandidateMutation.isPending}
                                onSave={(payload) => updateCandidateMutation.mutate({
                                  candidateId: candidate.id,
                                  payload,
                                })}
                                onDelete={() => deleteCandidateMutation.mutate(candidate.id)}
                              />
                            ))}
                          </section>
                        )}
                      {candidatesQuery.data && (
                          <p className="muted-copy">Active candidates: {candidatesQuery.data.filter((candidate) => candidate.is_active).length}</p>
                      )}
                      {turnoutQuery.data && (
                        <div className="turnout-summary">
                          {election.status === 'active' && (
                            <span className="turnout-live"><span className="access-dot" /> Live</span>
                          )}
                          <span><strong>{turnoutQuery.data.participants}</strong> / {turnoutQuery.data.eligible_voters} participants</span>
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
                          {election.status === 'active' && (
                            <span className="turnout-live"><span className="access-dot" /> Live</span>
                          )}
                          <span><strong>{turnoutQuery.data.participants}</strong> / {turnoutQuery.data.eligible_voters} participants</span>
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

                  {resultsQuery.data && (() => {
                    const results = resultsQuery.data
                    const highestVotes = Math.max(...results.candidate_totals.map((item) => item.votes), 0)
                    const isTie = results.tied_candidate_ids.length > 1
                    return (
                      <section className="results-panel" aria-label="Published results">
                        <div className="card-heading results-header">
                          <div>
                            <span className="section-kicker">Published results · version {results.version}</span>
                            <h3>Final count</h3>
                          </div>
                          <div className="results-actions">
                            <button
                              className="button button-secondary"
                              type="button"
                              onClick={() => downloadResultsReportCsv(election, results)}
                            >
                              <Download size={14} /> Download report
                            </button>
                            <button
                              className="button button-secondary"
                              type="button"
                              onClick={() => window.print()}
                            >
                              <Printer size={14} /> Print
                            </button>
                          </div>
                        </div>
                        <div className="result-list">
                          {results.candidate_totals.map((result) => {
                            const share = results.valid_ballots > 0
                              ? Math.round((result.votes / results.valid_ballots) * 1000) / 10
                              : 0
                            const isLeader = highestVotes > 0 && result.votes === highestVotes
                            return (
                              <div className="result-row-block" key={result.candidate_id}>
                                <div className="result-row">
                                  <span className="result-candidate-name">
                                    {result.candidate_name}
                                    {isLeader && (
                                      <span className="winner-badge">
                                        {isTie ? 'Tied' : 'Leading'}
                                      </span>
                                    )}
                                  </span>
                                  <span className="result-figures">
                                    <small>{share}%</small>
                                    <strong>{result.votes}</strong>
                                  </span>
                                </div>
                                <div className="result-bar-track" aria-hidden="true">
                                  <div className="result-bar-fill" style={{ width: `${share}%` }} />
                                </div>
                              </div>
                            )
                          })}
                        </div>
                        <div className="result-foot">
                          <span>{results.valid_ballots} ballots</span>
                          <span>{results.eligible_voters} eligible</span>
                          <span>{results.turnout_percentage}% turnout</span>
                          <span>Published {formatDate(results.published_at)}</span>
                        </div>
                      </section>
                    )
                  })()}

                  {candidatesQuery.data && candidatesQuery.data.length > 0 && organization?.role !== 'voter' && (
                    <div className="candidate-preview">
                      <h3>Candidates</h3>
                      {candidatesQuery.data.filter((candidate) => candidate.is_active).map((candidate) => (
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

              {organization &&
                ['org_admin', 'auditor'].includes(organization.role) && (
                  <OrganizationAuditViewer organizationId={activeOrganizationId} />
                )}
            </section>
          </div>
        )}
        <p className="workspace-disclaimer">Identity and ballot records are stored separately, but this design does not provide cryptographic anonymity.</p>
      </main>
      {aiStatusQuery.data?.enabled && (
        <AiAssistantWidget
          organizationId={activeOrganizationId || undefined}
          electionId={activeElectionId || undefined}
          electionTitle={election?.title}
        />
      )}
    </div>
  )
}

export default Workspace
