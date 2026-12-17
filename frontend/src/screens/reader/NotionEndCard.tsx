import { useState } from 'react'
import { getEndQuestions, messageOf, type NotionEnd, type QuestionToAsk } from '../../api.ts'
import { Notice } from '../../components/Notice.tsx'
import {
  type Answered,
  type Asked,
  type Given,
  QuestionCard,
  validated,
} from '../session/QuestionCard.tsx'
import '../session/SessionScreen.css'

type Step =
  | { name: 'offered' }
  | { name: 'later' }
  | {
      name: 'asking'
      questions: QuestionToAsk[]
      asked: Asked
      answered?: Answered
      right: number
    }
  | { name: 'done'; right: number; given: number }

/** The end of a notion already studied, in free reading (R37): 2 or 3 of its closed
 *  questions, if the student wants. Each answer counts as a review (FSRS, statistics),
 *  never for the day (R26). */
export function NotionEndCard({ end }: { end: NotionEnd }) {
  const [step, setStep] = useState<Step>({ name: 'offered' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const label = `Fin de la notion « ${end.title} »`

  async function start() {
    setBusy(true)
    setError(undefined)
    try {
      const questions = await getEndQuestions(end.notion_id)
      if (questions.length === 0) setStep({ name: 'done', right: 0, given: 0 })
      else setStep({ name: 'asking', questions, asked: askedOf(questions, 0), right: 0 })
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setBusy(false)
    }
  }

  async function answer(given: Given) {
    if (step.name !== 'asking') return
    setBusy(true)
    setError(undefined)
    try {
      const answered = await validated(null, step.asked, given)
      const right = step.right + (answered.correction?.correct ? 1 : 0)
      setStep({ ...step, answered, right })
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setBusy(false)
    }
  }

  function next() {
    if (step.name !== 'asking') return
    const k = step.questions.indexOf(step.asked.question) + 1
    if (k < step.questions.length) {
      setStep({ ...step, asked: askedOf(step.questions, k), answered: undefined })
    } else {
      setStep({ name: 'done', right: step.right, given: step.questions.length })
    }
  }

  if (step.name === 'later') return null
  if (step.name === 'asking') {
    const k = step.questions.indexOf(step.asked.question)
    return (
      <section className="card session-card notion-end-test" aria-label={label}>
        {error && <Notice>{error}</Notice>}
        <QuestionCard
          key={step.asked.question.id}
          asked={step.asked}
          answered={step.answered}
          sessionId={null}
          busy={busy}
          nextLabel={k + 1 < step.questions.length ? 'Question suivante' : 'Terminer'}
          onAnswer={(given) => void answer(given)}
          onNext={next}
        />
      </section>
    )
  }
  return (
    <section className="card notion-end" aria-label={label}>
      <div className="notion-end-text">
        <span className="label">{label}</span>
        <span>
          {step.name === 'offered'
            ? `Teste-toi avant de continuer : ${end.questions} questions, environ 1 minute.`
            : resultOf(step.right, step.given)}
        </span>
      </div>
      {error && <Notice>{error}</Notice>}
      {step.name === 'offered' && (
        <div className="actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => void start()}
          >
            Me tester
          </button>
          <button
            type="button"
            className="button ghost"
            onClick={() => setStep({ name: 'later' })}
          >
            Plus tard
          </button>
        </div>
      )}
    </section>
  )
}

function askedOf(questions: QuestionToAsk[], k: number): Asked {
  const label = `Fin de la notion · question ${k + 1} sur ${questions.length}`
  return { question: questions[k], label, shownAt: Date.now() }
}

/** What the test of a notion gave, and when its questions come back. */
function resultOf(right: number, given: number): string {
  if (given === 0) return "Tu as déjà répondu à ces questions aujourd'hui."
  const count = `${right} ${right > 1 ? 'réponses justes' : 'réponse juste'} sur ${given}.`
  return right < given
    ? `${count} Celles que tu as ratées reviendront bientôt dans ta file du jour.`
    : `${count} Ces questions reviendront plus tard dans ta file du jour.`
}
