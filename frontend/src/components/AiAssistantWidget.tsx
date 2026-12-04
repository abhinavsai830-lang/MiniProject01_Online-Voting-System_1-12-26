import { useEffect, useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Bot, Send, ShieldCheck, Sparkles, X } from 'lucide-react'
import {
  askAiAssistant,
  getApiErrorMessage,
  type AiHistoryTurn,
  type AiSourceReference,
} from '../services/api'

interface AiAssistantWidgetProps {
  organizationId?: string
  electionId?: string
  electionTitle?: string
}

interface ChatEntry {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: AiSourceReference[]
  fallbackUsed?: boolean
}

const suggestedQuestions = [
  'When does the election start and end?',
  'How do I cast my vote?',
  'What are the election rules?',
  'Where can I find candidate information?',
]

function AiAssistantWidget({
  organizationId,
  electionId,
  electionTitle,
}: AiAssistantWidgetProps) {
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState<ChatEntry[]>([])

  useEffect(() => {
    if (!open) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open])

  const askMutation = useMutation({
    mutationFn: (promptText: string) => {
      const history: AiHistoryTurn[] = messages.slice(-6).map((item) => ({
        role: item.role,
        content: item.content.slice(0, 1000),
      }))
      return askAiAssistant({
        question: promptText,
        organization_id: organizationId,
        election_id: electionId,
        history,
      })
    },
    onSuccess: (response) => {
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-assistant`,
          role: 'assistant',
          content: response.answer,
          sources: response.sources,
          fallbackUsed: response.fallback_used,
        },
      ])
    },
  })

  function submitQuestion(promptText: string) {
    const trimmed = promptText.trim()
    if (trimmed.length < 2 || askMutation.isPending) return
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: 'user', content: trimmed },
    ])
    setQuestion('')
    askMutation.mutate(trimmed)
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    submitQuestion(question)
  }

  return (
    <div className="ai-widget-container">
      {open && (
        <section
          className="ai-chat-panel"
          id="ai-assistant-panel"
          aria-label="AI Election Assistant"
        >
          <div className="ai-chat-header">
            <div className="ai-chat-title">
              <span className="ai-badge-icon" aria-hidden="true">
                <Sparkles size={15} />
              </span>
              <div>
                <strong>Election Assistant</strong>
                <small>
                  {electionTitle ? `Context: ${electionTitle}` : 'Approved voting guidance'}
                </small>
              </div>
            </div>
            <button
              className="dialog-close"
              type="button"
              aria-label="Close AI assistant"
              onClick={() => setOpen(false)}
            >
              <X size={16} />
            </button>
          </div>

          <p className="ai-neutrality-note">
            <ShieldCheck size={13} /> Neutral &amp; read-only · answers from approved election info only.
          </p>

          <div className="ai-messages" role="log" aria-live="polite">
            <div className="ai-message ai-message-assistant">
              <p>
                Hello! Ask me about election dates, voting instructions, rules, candidate profiles,
                published results, or troubleshooting.
              </p>
            </div>

            {messages.length === 0 && (
              <div className="ai-suggestions" aria-label="Suggested questions">
                {suggestedQuestions.map((item) => (
                  <button
                    key={item}
                    type="button"
                    className="ai-suggestion-chip"
                    disabled={askMutation.isPending}
                    onClick={() => submitQuestion(item)}
                  >
                    {item}
                  </button>
                ))}
              </div>
            )}

            {messages.map((item) => (
              <div
                key={item.id}
                className={
                  item.role === 'user'
                    ? 'ai-message ai-message-user'
                    : 'ai-message ai-message-assistant'
                }
              >
                <p>{item.content}</p>
                {item.sources && item.sources.length > 0 && (
                  <div className="ai-sources" aria-label="Sources">
                    <span>Sources:</span>
                    <ul>
                      {item.sources.map((source) => (
                        <li key={`${item.id}-${source.reference}`}>
                          {source.title}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ))}

            {askMutation.isPending && (
              <p className="workspace-loading" role="status">Checking approved election details…</p>
            )}
            {askMutation.isError && (
              <p className="form-error" role="alert">
                {getApiErrorMessage(askMutation.error)}
              </p>
            )}
          </div>

          <form className="ai-input-form" onSubmit={handleSubmit}>
            <input
              aria-label="Ask the Election Assistant"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Ask about dates, rules, or voting…"
              minLength={2}
              maxLength={1000}
              disabled={askMutation.isPending}
            />
            <button
              className="button button-primary ai-send-button"
              type="submit"
              aria-label="Send question"
              disabled={askMutation.isPending || question.trim().length < 2}
            >
              <Send size={14} />
            </button>
          </form>
        </section>
      )}

      <button
        className="ai-launcher button button-primary"
        type="button"
        aria-expanded={open}
        aria-controls="ai-assistant-panel"
        onClick={() => setOpen((prev) => !prev)}
      >
        <Bot size={16} /> {open ? 'Hide assistant' : 'Election Assistant'}
      </button>
    </div>
  )
}

export default AiAssistantWidget

