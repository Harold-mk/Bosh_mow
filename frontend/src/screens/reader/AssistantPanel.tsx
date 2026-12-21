import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import {
  addExchangeToQueue,
  answerVerification,
  type AssistantAction,
  askAssistant,
  type Conversation,
  type Exchange,
  getConversation,
  messageOf,
  openConversation,
  type UserQuestion,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import '../session/SessionScreen.css'

// marked and KaTeX: loaded with the first explanation shown.
const Markdown = lazy(() => import('../../components/Markdown.tsx'))

const FOLLOW_MS = 1500 // how often to look again while the assistant writes or grades
const QUOTED = 180 // characters of the passage quoted at the head of the panel
const REQUESTS: Record<AssistantAction, string> = {
  explain: 'Explique ce passage',
  why: 'Pourquoi ?',
  example: 'Un exemple',
  step_by_step: 'Pas à pas',
  code: 'Montre en code',
  develop: 'Développe',
  free: '',
}
// "Expliquer" is in the menu of the passage; the other actions are here (R30). On the
// document, they act on the last answer: they come once there is one.
const QUICK: AssistantAction[] = ['why', 'example', 'step_by_step', 'code', 'develop']

type Props = {
  resourceId: number
  page: number // the page read: a question on the document is tied to it (R35)
  conversation: Conversation | undefined
  link?: (question: UserQuestion) => string // free reading: where a question is reviewed
  onChange: (conversation: Conversation | undefined) => void // undefined: a new one
  onGo: (page: number) => void // show a page cited
  onClose: () => void
}

/** The assistant of the reader (T10, R30-R35): on a passage, quoted at its head, or on
 *  the document read, with no passage (R33); then each request with its explanation,
 *  its pages and its question of verification; quick actions and a question of the
 *  student below. */
export function AssistantPanel({
  resourceId,
  page,
  conversation,
  link,
  onChange,
  onGo,
  onClose,
}: Props) {
  const [question, setQuestion] = useState('')
  const [error, setError] = useState<string>()
  const thread = useRef<HTMLDivElement>(null)
  const exchanges = conversation?.exchanges ?? []
  const writing = exchanges.some((exchange) => exchange.status === 'pending')
  const waiting = writing || exchanges.some((exchange) => exchange.grading?.status === 'pending')
  const answered = exchanges.some((exchange) => exchange.status === 'done')

  // While the assistant writes or grades, the panel looks again.
  const id = conversation?.id
  useEffect(() => {
    if (!waiting || id === undefined) return
    const timer = window.setInterval(() => {
      getConversation(id).then(onChange, () => {})
    }, FOLLOW_MS)
    return () => window.clearInterval(timer)
  }, [waiting, id, onChange])

  // The thread shows its last message as it grows.
  const grown = exchanges.map((one) => `${one.status}${one.grading?.status ?? ''}`).join()
  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [id, grown])

  /** Show the conversation as it now is. */
  async function refresh() {
    if (conversation) onChange(await getConversation(conversation.id))
  }

  /** Ask the assistant, at the page read `at`; with no conversation yet, open one on
   *  the document (R33). */
  async function ask(action: AssistantAction, words?: string, at = page) {
    setError(undefined)
    try {
      let conversationId = conversation?.id
      if (conversationId === undefined) {
        const opened = await openConversation(resourceId, { page: at })
        onChange(opened)
        conversationId = opened.id
      }
      await askAssistant(conversationId, action, words, at)
      if (action === 'free') setQuestion('')
      onChange(await getConversation(conversationId))
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  /** Leave this conversation, to ask about the document from the start. */
  function startAgain() {
    setQuestion('')
    setError(undefined)
    onChange(undefined)
  }

  const passage = conversation?.passage ?? null
  const quoted =
    passage && passage.length > QUOTED ? `${passage.slice(0, QUOTED).trimEnd()}…` : passage
  const onDocument = passage === null
  const about = onDocument ? 'ce document' : 'ce passage'
  return (
    <aside aria-label="Assistant" className="assistant">
      <div className="assistant-head">
        <span className="label">Assistant</span>
        <span className="assistant-head-tools">
          {conversation && (
            <button
              type="button"
              className="tool"
              aria-label="Nouvelle conversation"
              title="Nouvelle conversation"
              onClick={startAgain}
            >
              <Icon name="plus" size={16} />
            </button>
          )}
          <button
            type="button"
            className="tool"
            aria-label="Fermer l'assistant"
            onClick={onClose}
          >
            <Icon name="close" size={16} />
          </button>
        </span>
      </div>
      <div ref={thread} className="assistant-thread">
        {conversation && quoted !== null && (
          <blockquote className="assistant-passage">
            <span className="label">
              Page {conversation.page}
              {conversation.notion_title && ` · ${conversation.notion_title}`}
            </span>
            « {quoted} »
          </blockquote>
        )}
        {!conversation && (
          <p className="hint">
            Pose ta question sur ce document : l'assistant répond à partir de la page que tu
            lis et des notions du chapitre, puis te pose une question pour vérifier. Pour un
            passage précis, sélectionne-le puis « Expliquer ».
          </p>
        )}
        {exchanges.map((exchange) => (
          <ExchangeView
            key={exchange.id}
            exchange={exchange}
            page={onDocument ? exchange.page : undefined}
            addable={exchange.notion_id !== null}
            link={link}
            onGo={onGo}
            onRetry={() =>
              void ask(exchange.action, exchange.question ?? undefined, exchange.page)
            }
            onChange={refresh}
          />
        ))}
      </div>
      {error && <Notice>{error}</Notice>}
      {(!onDocument || answered) && (
        <div role="group" aria-label="Actions rapides" className="assistant-quick">
          {QUICK.map((action) => (
            <button
              key={action}
              type="button"
              className="quick"
              disabled={writing || (action === 'develop' && !answered)}
              onClick={() => void ask(action)}
            >
              {REQUESTS[action]}
            </button>
          ))}
        </div>
      )}
      <form
        className="assistant-ask"
        onSubmit={(event) => {
          event.preventDefault()
          if (question.trim() && !writing) void ask('free', question)
        }}
      >
        <label htmlFor="assistant-question" className="visually-hidden">
          Question sur {about}
        </label>
        <input
          id="assistant-question"
          type="text"
          autoComplete="off"
          placeholder={`Pose ta question sur ${about}…`}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button type="submit" aria-label="Envoyer" disabled={writing || !question.trim()}>
          <Icon name="send" size={14} />
        </button>
      </form>
    </aside>
  )
}

type ExchangeProps = {
  exchange: Exchange
  page?: number // on the document: the page read when it was asked
  addable: boolean // its page is in a notion: its question may enter the queue
  link?: (question: UserQuestion) => string
  onGo: (page: number) => void
  onRetry: () => void
  onChange: () => Promise<void>
}

/** A request, then the assistant writing, its failure, or its reply. */
function ExchangeView({ exchange, page, addable, link, onGo, onRetry, onChange }: ExchangeProps) {
  return (
    <>
      <div className="assistant-request">
        {page !== undefined && <span className="assistant-request-page">Page {page}</span>}
        {exchange.action === 'free' ? exchange.question : REQUESTS[exchange.action]}
      </div>
      {exchange.status === 'pending' && (
        <p className="grading-wait" role="status">
          <span className="wait-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          L'assistant écrit…
        </p>
      )}
      {exchange.status === 'failed' && (
        <div className="assistant-failed">
          <span>L'assistant n'a pas pu répondre.</span>
          {exchange.detail && (
            <details className="detail">
              <summary>Détail</summary>
              {exchange.detail}
            </details>
          )}
          <button type="button" className="button secondary" onClick={onRetry}>
            Redemander
          </button>
        </div>
      )}
      {exchange.status === 'done' && exchange.explanation !== null && (
        <div className="assistant-reply">
          <Suspense fallback={<p className="assistant-plain">{exchange.explanation}</p>}>
            <Markdown text={exchange.explanation} />
          </Suspense>
          {exchange.pages.length > 0 && (
            <span className="assistant-source">
              {page === undefined ? 'Passage concerné' : 'Pages citées'} :{' '}
              {exchange.pages.map((page, k) => (
                <span key={page}>
                  {k > 0 && ', '}
                  <button
                    type="button"
                    className="page-link"
                    title="Afficher cette page"
                    onClick={() => onGo(page)}
                  >
                    page {page}
                  </button>
                </span>
              ))}
            </span>
          )}
          {exchange.out_of_book && (
            <span className="assistant-beyond">Hors du livre : {exchange.out_of_book}</span>
          )}
          {exchange.local && (
            <span className="hint">
              Réponse du modèle local, plus simple : Claude n'était pas disponible.
            </span>
          )}
        </div>
      )}
      {exchange.status === 'done' && exchange.verification && (
        <VerificationBox exchange={exchange} addable={addable} link={link} onChange={onChange} />
      )}
    </>
  )
}

type VerificationProps = {
  exchange: Exchange
  addable: boolean
  link?: (question: UserQuestion) => string
  onChange: () => Promise<void>
}

/** The question of verification (R32): answered and graded like an open answer, or
 *  passed; « Ajouter à ma file » makes it a question to review (R35). */
function VerificationBox({ exchange, addable, link, onChange }: VerificationProps) {
  const [text, setText] = useState('')
  const [passed, setPassed] = useState(false)
  const [added, setAdded] = useState<UserQuestion>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const check = exchange.verification
  const grading = exchange.grading
  if (!check) return null

  async function act(action: () => Promise<unknown>) {
    setBusy(true)
    setError(undefined)
    try {
      await action()
      await onChange()
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setBusy(false)
    }
  }

  const answering = exchange.answer_text === null && !passed
  return (
    <div className="verification">
      <div className="verification-head">
        <span className="label">Question de vérification</span>
        {grading?.status === 'done' &&
          (grading.correct ? (
            <span className="badge correct">
              <Icon name="check" size={14} />
              Juste
            </span>
          ) : (
            <span className="badge review">
              <Icon name="redo" size={14} />À revoir
            </span>
          ))}
      </div>
      <span className="verification-statement">{check.statement}</span>
      {answering && (
        <>
          <label htmlFor={`verification-${exchange.id}`} className="visually-hidden">
            Ta réponse
          </label>
          <textarea
            id={`verification-${exchange.id}`}
            className="field"
            rows={2}
            placeholder="Écris ta réponse…"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="actions">
            <button
              type="button"
              className="button primary"
              disabled={!text.trim() || busy}
              onClick={() => void act(() => answerVerification(exchange.id, text.trim()))}
            >
              Valider
            </button>
            <button type="button" className="button ghost" onClick={() => setPassed(true)}>
              Passer
            </button>
          </div>
        </>
      )}
      {exchange.answer_text !== null && (
        <span className="verification-answer">Ta réponse : {exchange.answer_text}</span>
      )}
      {grading?.status === 'pending' && (
        <span className="hint" role="status">
          Correction en cours…
        </span>
      )}
      {grading?.status === 'failed' && exchange.answer_text !== null && (
        <>
          <span className="hint">Ta réponse n'a pas pu être corrigée.</span>
          {grading.detail && (
            <details className="detail">
              <summary>Détail</summary>
              {grading.detail}
            </details>
          )}
          <div className="actions">
            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() =>
                void act(() => answerVerification(exchange.id, exchange.answer_text ?? ''))
              }
            >
              Réessayer
            </button>
          </div>
        </>
      )}
      {grading?.status === 'done' && (
        <>
          {grading.comment && <span>{grading.comment}</span>}
          {!grading.correct && <span>Réponse attendue : {check.expected_answer}</span>}
          {grading.provisional && (
            <span className="hint">
              Corrigée par le modèle local : Claude n'était pas disponible.
            </span>
          )}
        </>
      )}
      {passed && exchange.answer_text === null && (
        <span>Réponse attendue : {check.expected_answer}</span>
      )}
      {error && <Notice>{error}</Notice>}
      {addable &&
        (exchange.user_question_id === null ? (
          <div className="actions">
            <button
              type="button"
              className="button ghost"
              disabled={busy}
              onClick={() => void act(async () => setAdded(await addExchangeToQueue(exchange.id)))}
            >
              <Icon name="plus" size={16} />
              Ajouter à ma file
            </button>
          </div>
        ) : (
          <span className="hint">
            Dans « Créées par toi » : relis-la avant qu'elle entre dans ta file.{' '}
            {added && link && <Link to={link(added)}>Voir mes questions</Link>}
          </span>
        ))}
    </div>
  )
}
