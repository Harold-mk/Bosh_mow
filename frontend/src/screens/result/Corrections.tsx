import { useEffect, useRef, useState } from 'react'
import {
  type ContestView,
  contestQuestion,
  messageOf,
  type QuestionResult,
  type Report,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { count } from '../../format.ts'
import { French, OriginalToggle, useFrench, useShown } from '../../french.tsx'
import { ExamCase } from '../exam/Taking.tsx'
import { CriteriaChecked } from '../session/QuestionCard.tsx'
import '../exam/ExamScreen.css'

const LETTERS = ['A', 'B', 'C', 'D']
const CONFIDENCES = { sure: 'sûr', hesitant: 'hésitant', guess: 'au hasard' }

type Props = {
  report: Report
  practicalName: string // "problème" or "épreuve pratique"
  onContested: (questionId: number, contest: ContestView) => void
  onShowCourse: (resourceId: number, page: number) => void
}

/** Correction détaillée: each question, opened on demand, the mistakes made while sure
 *  first (R10); a question without all its points can be contested once (R22, T8). */
export function Corrections({ report, practicalName, onContested, onShowCourse }: Props) {
  const [opened, setOpened] = useState<Set<number>>(() => new Set())
  const [contesting, setContesting] = useState<QuestionResult>()
  // The French of the whole correction (T9).
  const shown = useFrench(
    report.questions.flatMap((question) => [
      question.statement,
      question.case,
      question.data,
      ...question.options.map((option) => option.text),
      ...question.criteria.map((result) => result.criterion),
      ...question.solution,
      question.format === 'open' ? question.expected : null,
      ...(question.contest?.points ?? []).map((point) => point.point),
    ]),
  )

  function toggle(questionId: number) {
    const changed = new Set(opened)
    if (changed.has(questionId)) changed.delete(questionId)
    else changed.add(questionId)
    setOpened(changed)
  }

  return (
    <French.Provider value={shown}>
      <section className="card result-section">
        <div className="result-section-head">
          <h2>Correction détaillée</h2>
          <OriginalToggle shown={shown} />
        </div>
        <div
          className={
            shown.waiting(...report.questions.map((question) => question.statement))
              ? 'result-questions translating'
              : 'result-questions'
          }
        >
          {report.questions.map((question) => {
            const open = opened.has(question.id)
            return (
              <div key={question.id} className="result-question">
                <button
                  type="button"
                  className="result-question-head"
                  aria-expanded={open}
                  onClick={() => toggle(question.id)}
                >
                  <span className={open ? 'result-chevron open' : 'result-chevron'}>
                    <Icon name="next" size={16} />
                  </span>
                  <span className="mono result-number">{question.number}</span>
                  <span className="result-statement">
                    {question.practical && <span className="chip">{practicalName}</span>}
                    <span lang={shown.lang(question.statement)}>
                      {shown.text(question.statement)}
                    </span>
                  </span>
                  <span className="mono">
                    {question.points} / {question.out_of}
                  </span>
                  <Verdict question={question} />
                </button>
                {open && (
                  <Correction
                    question={question}
                    onContest={() => setContesting(question)}
                    onShowCourse={() => onShowCourse(question.resource_id, question.first_page)}
                  />
                )}
              </div>
            )
          })}
        </div>
        {contesting && (
          <ContestDialog
            question={contesting}
            onSent={(contest) => {
              onContested(contesting.id, contest)
              setContesting(undefined)
            }}
            onCancel={() => setContesting(undefined)}
          />
        )}
      </section>
    </French.Provider>
  )
}

function Verdict({ question }: { question: QuestionResult }) {
  if (question.points === question.out_of) {
    return (
      <span className="badge correct">
        <Icon name="check" size={14} />
        Juste
      </span>
    )
  }
  if (question.points > 0) return <span className="badge partial">En partie</span>
  return (
    <span className="badge review">
      <Icon name="redo" size={14} />À revoir
    </span>
  )
}

type CorrectionProps = {
  question: QuestionResult
  onContest: () => void
  onShowCourse: () => void
}

/** A question corrected: the answer given and its confidence, the criteria or the steps
 *  checked by Claude, what was expected, and its contest. */
function Correction({ question, onContest, onShowCourse }: CorrectionProps) {
  const confidence = question.confidence
    ? `Confiance : ${CONFIDENCES[question.confidence]}`
    : 'Confiance non indiquée'
  const answered = question.chosen_option !== null || question.answer !== null
  const shown = useShown()
  return (
    <div className="result-correction">
      {(question.case || question.data) && (
        <ExamCase caseText={question.case} data={question.data} />
      )}
      {question.format === 'mcq' ? (
        <>
          <span className="label">
            {answered ? 'Ta réponse' : 'Pas de réponse'} · {confidence}
          </span>
          <Options question={question} />
        </>
      ) : (
        <div className="given">
          <span className="label">Ta réponse · {confidence}</span>
          {question.answer ?? 'Pas de réponse'}
        </div>
      )}
      {question.priority && (
        <p className="priority">
          <strong>Tu étais sûr de toi.</strong>{' '}
          {question.practical
            ? "C'est l'erreur qu'on retient le mieux une fois corrigée : relis bien la solution."
            : 'Cette erreur revient dès demain dans ta file.'}
        </p>
      )}
      {question.criteria.length > 0 && (
        <CriteriaChecked
          criteria={question.criteria}
          comment={question.comment}
          title={question.practical ? 'Étapes vérifiées par Claude' : 'Critères vérifiés par Claude'}
        />
      )}
      {question.format !== 'mcq' && (
        <div className="correction">
          <span className="label">Correction</span>
          {question.solution.length > 0 ? (
            <ol className="result-solution">
              {question.solution.map((step, k) => (
                <li key={k} lang={shown.lang(step)}>
                  {shown.text(step)}
                </li>
              ))}
            </ol>
          ) : question.format === 'open' ? (
            <span lang={shown.lang(question.expected ?? '')}>
              {shown.text(question.expected ?? '')}
            </span>
          ) : (
            <span>
              Réponse attendue : <strong>{question.expected}</strong>
            </span>
          )}
          {question.explanation && <span>{question.explanation}</span>}
        </div>
      )}
      {question.contest && <Contest contest={question.contest} />}
      <div className="actions">
        <button type="button" className="button ghost" onClick={onShowCourse}>
          Voir le cours
        </button>
        {question.can_contest && (
          <button type="button" className="button ghost" onClick={onContest}>
            Contester ce point
          </button>
        )}
      </div>
    </div>
  )
}

/** The options of an MCQ as they were shown: the right one, and a wrong choice, with
 *  their explanation. */
function Options({ question }: { question: QuestionResult }) {
  const shown = useShown()
  return (
    <div className="options">
      {question.options.map((option, k) => {
        const chosen = option.number === question.chosen_option
        const wrong = chosen && !option.correct
        return (
          <div
            key={option.number}
            className={`option result${option.correct ? ' right' : ''}${wrong ? ' wrong' : ''}`}
          >
            <span className="option-key">{LETTERS[k]}</span>
            <span className="option-body">
              <span className="option-text" lang={shown.lang(option.text)}>
                {shown.text(option.text)}
              </span>
              {(option.correct || wrong) && (
                <span className="option-explanation">
                  <strong>{option.correct ? 'Bonne réponse.' : 'Ton choix.'}</strong>{' '}
                  {option.explanation}
                </span>
              )}
            </span>
          </div>
        )
      })}
    </div>
  )
}

/** Where a contest stands: judged by Claude in the background, point by point. */
function Contest({ contest }: { contest: ContestView }) {
  const shown = useShown()
  if (contest.status === 'pending') {
    return (
      <p className="grading-wait" role="status">
        <span className="wait-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        Contestation envoyée : Claude réexamine ta réponse point par point.
      </p>
    )
  }
  if (contest.status === 'failed') {
    return (
      <p className="grading-wait" role="status">
        Claude n'a pas pu réexaminer ta réponse. Tu peux la contester à nouveau.
      </p>
    )
  }
  const accepted = contest.status === 'accepted'
  return (
    <div className="criteria">
      <span className="label">
        {accepted
          ? `Contestation acceptée : ${count(contest.added, 'point ajouté', 'points ajoutés')}`
          : 'Contestation examinée : ta note reste la même'}
      </span>
      <ul>
        {contest.points.map((point, k) => (
          <li key={k} className={point.met ? 'met' : 'missed'}>
            <span className="criterion-mark" aria-hidden="true">
              <Icon name={point.met ? 'check' : 'close'} size={12} />
            </span>
            <span className="criterion-body">
              <span className="visually-hidden">{point.met ? 'Accordé : ' : 'Refusé : '}</span>
              <span lang={shown.lang(point.point)}>{shown.text(point.point)}</span>
              <span className="criterion-comment">{point.response}</span>
            </span>
          </li>
        ))}
      </ul>
      {contest.response && <p className="claude-comment">{contest.response}</p>}
    </div>
  )
}

type DialogProps = {
  question: QuestionResult
  onSent: (contest: ContestView) => void
  onCancel: () => void
}

/** Contester ce point: the student's argument, sent to Claude, who re-examines the
 *  question with the same criteria (T8). */
function ContestDialog({ question, onSent, onCancel }: DialogProps) {
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState<string>()
  const field = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    field.current?.focus()
  }, [])

  async function send() {
    setSending(true)
    setProblem(undefined)
    try {
      onSent(await contestQuestion(question.id, text.trim()))
    } catch (reason) {
      setProblem(messageOf(reason))
      setSending(false)
    }
  }

  return (
    <div
      className="dialog-backdrop"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onCancel()
      }}
    >
      <div
        className="card dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="contest-title"
      >
        <span className="label">Question {question.number}</span>
        <h2 id="contest-title">Contester ce point</h2>
        <p>
          Explique pourquoi ta réponse mérite plus de points. Claude réexamine ta copie avec
          les mêmes critères et te répond point par point. Une question ne se conteste
          qu'une fois, et ta note ne peut pas baisser.
        </p>
        {problem && <Notice>{problem}</Notice>}
        <label htmlFor="contest-text" className="label">
          Ton argument
        </label>
        <textarea
          id="contest-text"
          ref={field}
          className="field"
          rows={4}
          placeholder="Par exemple : j'ai bien donné la formule, seul l'arrondi diffère…"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <div className="actions">
          <button
            type="button"
            className="button primary"
            disabled={text.trim() === '' || sending}
            onClick={() => void send()}
          >
            Envoyer
          </button>
          <button type="button" className="button ghost" disabled={sending} onClick={onCancel}>
            Annuler
          </button>
        </div>
      </div>
    </div>
  )
}
