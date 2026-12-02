import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CircleAlert } from 'lucide-react'
import { getApiErrorMessage, getOrganizationAudit, type AuditFilters } from '../services/api'

interface OrganizationAuditViewerProps {
  organizationId: string
}

const pageSize = 20

function toUtcInstant(value: string) {
  return value ? new Date(value).toISOString() : undefined
}

function OrganizationAuditViewer({ organizationId }: OrganizationAuditViewerProps) {
  const [offset, setOffset] = useState(0)
  const [filters, setFilters] = useState<AuditFilters>({})
  const [draft, setDraft] = useState({
    startAt: '',
    endAt: '',
    eventType: '',
    actorId: '',
    electionId: '',
  })
  const auditQuery = useQuery({
    queryKey: ['organization-audit', organizationId, filters, offset],
    queryFn: () =>
      getOrganizationAudit(organizationId, { ...filters, limit: pageSize, offset }),
  })

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setOffset(0)
    setFilters({
      start_at: toUtcInstant(draft.startAt),
      end_at: toUtcInstant(draft.endAt),
      event_type: draft.eventType.trim() || undefined,
      actor_id: draft.actorId.trim() || undefined,
      election_id: draft.electionId.trim() || undefined,
    })
  }

  return (
    <section className="workspace-card audit-viewer" aria-label="Organization audit history">
      <div className="card-heading">
        <div>
          <span className="section-kicker">Administration</span>
          <h2>Audit history</h2>
        </div>
      </div>
      <form className="audit-filter-form" onSubmit={applyFilters}>
        <label>Action type
          <input
            value={draft.eventType}
            onChange={(event) => setDraft({ ...draft, eventType: event.target.value })}
            maxLength={80}
            placeholder="election.updated"
          />
        </label>
        <label>Actor UUID
          <input
            value={draft.actorId}
            onChange={(event) => setDraft({ ...draft, actorId: event.target.value })}
            placeholder="Filter by administrator"
          />
        </label>
        <label>Election UUID
          <input
            value={draft.electionId}
            onChange={(event) => setDraft({ ...draft, electionId: event.target.value })}
            placeholder="Filter by election"
          />
        </label>
        <label>From
          <input
            type="datetime-local"
            value={draft.startAt}
            onChange={(event) => setDraft({ ...draft, startAt: event.target.value })}
          />
        </label>
        <label>To
          <input
            type="datetime-local"
            value={draft.endAt}
            onChange={(event) => setDraft({ ...draft, endAt: event.target.value })}
          />
        </label>
        <button className="button button-secondary" type="submit">Apply filters</button>
      </form>

      {auditQuery.isPending ? (
        <p className="workspace-loading" role="status">Loading audit history…</p>
      ) : auditQuery.isError ? (
        <p className="form-error" role="alert">
          <CircleAlert size={15} /> {getApiErrorMessage(auditQuery.error)}
        </p>
      ) : auditQuery.data.items.length === 0 ? (
        <p className="empty-copy">No audit events match these filters.</p>
      ) : (
        <>
          <div className="audit-event-list">
            {auditQuery.data.items.map((item) => (
              <article className="audit-event" key={item.id}>
                <div className="audit-event-heading">
                  <strong>{item.event_type}</strong>
                  <time dateTime={item.created_at}>
                    {new Intl.DateTimeFormat(undefined, {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                    }).format(new Date(item.created_at))}
                  </time>
                </div>
                <p>
                  Actor <code>{item.actor_id ?? 'system'}</code>
                  {' · '}{item.resource_type}
                  {item.resource_id ? ` · ${item.resource_id}` : ''}
                </p>
                {Object.keys(item.metadata).length > 0 && (
                  <pre>{JSON.stringify(item.metadata, null, 2)}</pre>
                )}
              </article>
            ))}
          </div>
          <div className="audit-pagination">
            <span>{auditQuery.data.total} events</span>
            <div>
              <button
                className="button button-secondary"
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - pageSize))}
              >
                Previous
              </button>
              <button
                className="button button-secondary"
                type="button"
                disabled={!auditQuery.data.has_more}
                onClick={() => setOffset(offset + pageSize)}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  )
}

export default OrganizationAuditViewer
