import { useState } from 'react'
import {
  addUserQuestion,
  messageOf,
  type Notion,
  removeUserQuestion,
  retryUserQuestion,
  type Reviewed,
  type UserQuestion,
} from '../../api.ts'
import { Notice } from '../../components/Notice.tsx'

type FormProps = {
  onAdd: (statement: string) => Promise<void>
  onCancel: () => void
}

/** "Créer une question" on the Chapitre page (T4): Claude then writes what grading it
 *  needs, and the student reviews it before it enters the reviews. */
export function QuestionForm({ onAdd, onCancel }: FormProps) {
  const [statement, setStatement] = useState('')
  const [busy, setBusy] = useState(false)

  async function add() {
    if (!statement.trim() || busy) return
    setBusy(true)
    try {
      await onAdd(statement.trim())
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="question-form">
      <label htmlFor="new-question" className="label">
        Ta question
      </label>
      <textarea
        id="new-question"
        className="field"
        rows={2}
        autoFocus
        placeholder="Par exemple : pourquoi préfère-t-on l'écart-type à la variance pour interpréter ?"
        value={statement}
        onChange={(event) => setStatement(event.target.value)}
      />
      <span className="hint">
        L'IA rédige la réponse attendue à partir du cours. Tu pourras la relire avant qu'elle
        entre dans ta file.
      </span>
      <div className="actions">
        <button
          type="button"
          className="button primary"
          disabled={!statement.trim() || busy}
          onClick={() => void add()}
        >
          Ajouter
        </button>
        <button type="button" className="button ghost" onClick={onCancel}>
          Annuler
        </button>
      </div>
    </div>
  )
}

type ListProps = {
  questions: UserQuestion[]
  notions: Notion[] // of the chapter
  chapterNumber: number
  onChange: () => Promise<void> // a question changed: show the chapter as it now is
}

/** "Créées par toi": the questions written by the student, where each one stands, and
 *  what can be done with it: review Claude's completion, ask again, complete it alone,
 *  drop it until it is added. */
export function WrittenList({ questions, notions, chapterNumber, onChange }: ListProps) {
  const [open, setOpen] = useState<number>() // the question being reviewed
  const [error, setError] = useState<string>()

  async function act(action: () => Promise<unknown>) {
    setError(undefined)
    try {
      await action()
      await onChange()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  if (questions.length === 0) {
    return (
      <p className="hint">
        Tu n'as pas encore créé de question sur ce chapitre. Crée-en une ici, ou depuis un
        passage du cours dans le lecteur.
      </p>
    )
  }
  return (
    <>
      {error && <Notice>{error}</Notice>}
      <ul className="question-list">
        {questions.map((question) => {
          const notionId = question.proposal?.notion_id ?? addedTo(question, notions)
          const notion = notions.find((one) => one.id === notionId)
          const draft = question.status !== 'added'
          const reviewing = open === question.id && draft
          return (
            <li key={question.id}>
              <span className="question-text">
                <span>{question.statement}</span>
                <span className="chips">
                  {notion && (
                    <span className="chip">
                      Notion {chapterNumber}.{notion.number}
                    </span>
                  )}
                  {question.page !== null && <span className="chip">Depuis un passage</span>}
                </span>
                <span className="hint">{lineOf(question)}</span>
                {question.status === 'failed' && question.detail && (
                  <details className="detail">
                    <summary>Détail</summary>
                    {question.detail}
                  </details>
                )}
              </span>
              <span className="written-actions">
                {question.status === 'ready' && !reviewing && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setOpen(question.id)}
                  >
                    Relire
                  </button>
                )}
                {question.status === 'failed' && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => void act(() => retryUserQuestion(question.id))}
                  >
                    Réessayer
                  </button>
                )}
                {(question.status === 'waiting' || question.status === 'failed') &&
                  !reviewing && (
                    <button
                      type="button"
                      className="button ghost"
                      onClick={() => setOpen(question.id)}
                    >
                      Compléter moi-même
                    </button>
                  )}
                {draft && !reviewing && (
                  <button
                    type="button"
                    className="button ghost"
                    title="Supprimer cette question"
                    onClick={() => void act(() => removeUserQuestion(question.id))}
                  >
                    Supprimer
                  </button>
                )}
                {!draft && <span className="notion-status">Ajoutée</span>}
              </span>
              {reviewing && (
                <QuestionReview
                  question={question}
                  notions={notions}
                  chapterNumber={chapterNumber}
                  onAdd={(reviewed) =>
                    act(async () => {
                      await addUserQuestion(question.id, reviewed)
                      setOpen(undefined)
                    })
                  }
                  onClose={() => setOpen(undefined)}
                />
              )}
            </li>
          )
        })}
      </ul>
    </>
  )
}

type ReviewProps = {
  question: UserQuestion
  notions: Notion[]
  chapterNumber: number
  onAdd: (reviewed: Reviewed) => Promise<void>
  onClose: () => void
}

/** The review of a question before it enters the reviews (T4): Claude's completion, to
 *  correct if need be, and its wording or Claude's; or, while Claude is away, the
 *  expected answer and the criteria written alone. */
function QuestionReview({ question, notions, chapterNumber, onAdd, onClose }: ReviewProps) {
  const proposal = question.proposal
  const candidates = notions.filter(
    (notion) =>
      question.page === null ||
      (notion.resource_id === question.resource_id &&
        notion.first_page <= question.page &&
        question.page <= notion.last_page),
  )
  const [notionId, setNotionId] = useState(proposal?.notion_id ?? candidates[0]?.id)
  const [theirs, setTheirs] = useState(false) // Claude's wording chosen
  const [expected, setExpected] = useState(proposal?.expected_answer ?? '')
  const [criteria, setCriteria] = useState(proposal?.criteria.join('\n') ?? '')
  const [errors, setErrors] = useState(proposal?.frequent_errors.join('\n') ?? '')
  const [busy, setBusy] = useState(false)
  const notion = notions.find((one) => one.id === notionId)
  const ready = notion !== undefined && expected.trim() !== '' && linesOf(criteria).length > 0

  async function add() {
    if (!notion || !ready) return
    // Claude's pages on its notion; the whole notion when written alone.
    const pages =
      proposal && proposal.notion_id === notion.id
        ? { first_page: proposal.first_page, last_page: proposal.last_page }
        : { first_page: notion.first_page, last_page: notion.last_page }
    setBusy(true)
    try {
      await onAdd({
        statement: theirs && proposal?.reformulation ? proposal.reformulation : question.statement,
        notion_id: notion.id,
        type: proposal?.type ?? 'concept',
        level: proposal?.level ?? 'explain',
        difficulty: proposal?.difficulty ?? 2,
        ...pages,
        expected_answer: expected.trim(),
        criteria: linesOf(criteria),
        frequent_errors: linesOf(errors),
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="question-review">
      {question.passage && (
        <blockquote className="review-passage">« {question.passage} »</blockquote>
      )}
      {proposal?.reformulation && (
        <div role="radiogroup" aria-label="Formulation" className="wordings">
          <button
            type="button"
            role="radio"
            aria-checked={!theirs}
            className="wording"
            onClick={() => setTheirs(false)}
          >
            <span className="label">Ta formulation</span>
            {question.statement}
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={theirs}
            className="wording"
            onClick={() => setTheirs(true)}
          >
            <span className="label">Proposée par Claude, plus précise</span>
            {proposal.reformulation}
          </button>
        </div>
      )}
      {proposal?.out_of_course && (
        <Notice>
          Claude n'a pas trouvé la réponse dans le cours : il l'a écrite avec ce qu'on sait du
          domaine. Vérifie-la avant de l'ajouter.
        </Notice>
      )}
      {proposal || candidates.length <= 1 ? (
        notion && (
          <span className="hint">
            Notion {chapterNumber}.{notion.number} · {notion.title}
          </span>
        )
      ) : (
        <div className="review-field">
          <label htmlFor={`notion-${question.id}`} className="label">
            Notion
          </label>
          <select
            id={`notion-${question.id}`}
            className="field"
            value={notionId}
            onChange={(event) => setNotionId(Number(event.target.value))}
          >
            {candidates.map((one) => (
              <option key={one.id} value={one.id}>
                {chapterNumber}.{one.number} · {one.title}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="review-field">
        <label htmlFor={`expected-${question.id}`} className="label">
          Réponse attendue
        </label>
        <textarea
          id={`expected-${question.id}`}
          className="field"
          rows={3}
          value={expected}
          onChange={(event) => setExpected(event.target.value)}
        />
      </div>
      <div className="review-field">
        <label htmlFor={`criteria-${question.id}`} className="label">
          Ce qu'une bonne réponse doit dire
        </label>
        <textarea
          id={`criteria-${question.id}`}
          className="field"
          rows={3}
          value={criteria}
          onChange={(event) => setCriteria(event.target.value)}
        />
        <span className="hint">
          Un critère par ligne, quatre au plus : ta réponse sera juste si elle les dit tous.
        </span>
      </div>
      <div className="review-field">
        <label htmlFor={`errors-${question.id}`} className="label">
          Erreurs fréquentes (facultatif)
        </label>
        <textarea
          id={`errors-${question.id}`}
          className="field"
          rows={2}
          value={errors}
          onChange={(event) => setErrors(event.target.value)}
        />
      </div>
      {notion && (
        <span className="hint">
          {notion.studied
            ? "Elle entrera dans ta file du jour dès aujourd'hui."
            : "Elle sera posée au test de la notion, quand tu l'étudieras."}
        </span>
      )}
      <div className="actions">
        <button
          type="button"
          className="button primary"
          disabled={!ready || busy}
          onClick={() => void add()}
        >
          Ajouter à mes révisions
        </button>
        <button type="button" className="button ghost" onClick={onClose}>
          Fermer
        </button>
      </div>
    </div>
  )
}

/** The lines of a field, one item per line, the empty ones left out. */
function linesOf(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
}

/** The notion a question was added to. */
function addedTo(question: UserQuestion, notions: Notion[]): number | undefined {
  return notions.find((notion) => notion.questions.some((one) => one.id === question.question_id))
    ?.id
}

/** Where a question written by the student stands, in a line. */
function lineOf(question: UserQuestion): string {
  switch (question.status) {
    case 'waiting':
      return question.detail
        ? 'En attente de Claude : elle sera complétée à son retour, ou par toi.'
        : 'Claude rédige la réponse attendue et les critères…'
    case 'ready':
      return "Complétée par Claude : relis-la avant qu'elle entre dans ta file."
    case 'failed':
      return "Claude n'a pas pu la compléter : redemande-le, ou complète-la toi-même."
    case 'added':
      return 'Dans tes révisions.'
  }
}
