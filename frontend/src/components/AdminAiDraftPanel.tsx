import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Check, CircleAlert, Copy, Sparkles } from 'lucide-react'
import {
  generateAdminAiDraft,
  getApiErrorMessage,
  type AiAdminDraftResponse,
  type AiDraftType,
} from '../services/api'

interface AdminAiDraftPanelProps {
  electionId: string
}

const draftTypes: Array<{ value: AiDraftType; label: string }> = [
  { value: 'announcement', label: 'Election announcement' },
  { value: 'voter_notification', label: 'Voter notification message' },
  { value: 'faq', label: 'Election FAQ' },
  { value: 'policy_summary', label: 'Policy & instructions summary' },
  { value: 'candidate_summary', label: 'Neutral candidate overview' },
]

function AdminAiDraftPanel({ electionId }: AdminAiDraftPanelProps) {
  const [draftType, setDraftType] = useState<AiDraftType>('announcement')
  const [notes, setNotes] = useState('')
  const [draft, setDraft] = useState<AiAdminDraftResponse | null>(null)
  const [copied, setCopied] = useState(false)

  const draftMutation = useMutation({
    mutationFn: () =>
      generateAdminAiDraft({
        election_id: electionId,
        draft_type: draftType,
        notes: notes.trim() || undefined,
      }),
    onSuccess: (result) => {
      setDraft(result)
      setCopied(false)
    },
  })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    draftMutation.mutate()
  }

  async function copyDraft() {
    if (!draft) return
    try {
      await navigator.clipboard.writeText(`${draft.title}\n\n${draft.content}`)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="ai-draft-panel" aria-label="Admin AI drafting assistant">
      <div className="ai-draft-header">
        <h3>
          <Sparkles size={14} /> AI communication drafter
        </h3>
        <span className="role-label">Review required</span>
      </div>
      <p className="muted-copy">
        Draft announcements or summaries from approved election details. Drafts are never sent or
        published automatically.
      </p>
      <form className="stack-form" onSubmit={handleSubmit}>
        <label>
          Draft type
          <select
            value={draftType}
            onChange={(event) => setDraftType(event.target.value as AiDraftType)}
          >
            {draftTypes.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Optional administrator notes
          <input
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            maxLength={500}
            placeholder="e.g. Mention helpdesk email or voting deadline reminder"
          />
        </label>
        <button className="button button-secondary" disabled={draftMutation.isPending}>
          {draftMutation.isPending ? 'Generating draft…' : 'Generate draft'}
        </button>
      </form>

      {draftMutation.isError && (
        <p className="form-error" role="alert">
          <CircleAlert size={14} /> {getApiErrorMessage(draftMutation.error)}
        </p>
      )}

      {draft && (
        <div className="ai-draft-output">
          <div className="ai-draft-output-header">
            <strong>{draft.title}</strong>
            <button
              className="button button-secondary"
              type="button"
              onClick={() => void copyDraft()}
            >
              {copied ? <Check size={13} /> : <Copy size={13} />}
              {copied ? 'Copied' : 'Copy draft'}
            </button>
          </div>
          <pre>{draft.content}</pre>
          <small>Requires administrator review and approval before manual publication.</small>
        </div>
      )}
    </section>
  )
}

export default AdminAiDraftPanel

