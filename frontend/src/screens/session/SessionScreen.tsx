import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import {
  decideThought,
  endSession,
  getNextNotion,
  getThoughts,
  getToday,
  messageOf,
  type NotionToStudy,
  nextQuestion,
  type QuestionToAsk,
  startQueue,
  type Thought,
  type Today,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { count } from '../../format.ts'
import { setFullscreen } from '../../fullscreen.ts'
import { useChime } from '../../sound.ts'
import { SESSION_SECONDS } from '../../study.ts'
import { ReaderOverlay } from '../reader/ReaderOverlay.tsx'
import { AwayCheck } from './AwayCheck.tsx'
import { Bilan, type Sitting } from './Bilan.tsx'
import { Chrono, Progress } from './Chrono.tsx'
import { ExerciseCard } from './ExerciseCard.tsx'
import { FocusHeader } from './FocusHeader.tsx'
import { FocusTools } from './FocusTools.tsx'
import {
  type Answered,
  type Asked,
  type Given,
  QuestionCard,
  validated,
} from './QuestionCard.tsx'
import { leaving, type Result, resultOf, withClaim, withGrading } from './Review.tsx'
import './SessionScreen.css'
import { ThoughtSorting } from './ThoughtSorting.tsx'

/** The daily queue once started: its questions at the start (R26), and its clock. */
type Started = { id: number; planned: number; startedAt: number }

/** Why a session ends: its queue is empty, its time is up, or the student stops. */
type Ending = 'done' | 'time' | 'later'

type Phase =
  | { kind: 'ready' } // R16: the box to tick, then Commencer
  | { kind: 'question'; asked: Asked }
  | { kind: 'corrected'; asked: Asked; answered: Answered; next: QuestionToAsk | null }
  | { kind: 'sorting'; thoughts: Thought[]; ending: Ending } // R17, before the end
  | { kind: 'ended'; ending: Ending; rest: number; minimumDone: boolean }

/** Session: the daily queue, the minimum session (R12), in full screen and without the
 *  sidebar (R16). Its questions come one by one with their correction (T5), and its
 *  solo problems with the worked example of their notion while it is offered (R14),
 *  under a 15-minute clock; thoughts are put aside (R17) and wandering is counted (R18). */
export function SessionScreen() {
  const navigate = useNavigate()
  const [day, setDay] = useState<Today>()
  const [notion, setNotion] = useState<NotionToStudy | null>(null)
  const [phase, setPhase] = useState<Phase>({ kind: 'ready' })
  const [session, setSession] = useState<Started>()
  const [answered, setAnswered] = useState<number[]>([]) // each question answered, once
  const [results, setResults] = useState<Result[]>([]) // reviewed at the end (R10)
  const [now, setNow] = useState(() => Date.now())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [course, setCourse] = useState<QuestionToAsk>() // its pages open in the reader
  const working = useRef(false) // a call is on its way: another one is not sent

  useEffect(() => {
    Promise.all([getToday(), getNextNotion()]).then(
      ([today, next]) => {
        setDay(today)
        setNotion(next)
      },
      (reason: unknown) => setError(messageOf(reason)),
    )
    return () => setFullscreen(false) // leaving the screen leaves the full screen
  }, [])

  // The clock runs while questions are asked.
  const asking = phase.kind === 'question' || phase.kind === 'corrected'
  useEffect(() => {
    if (!asking) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [asking])
  const elapsed = session ? Math.floor((now - session.startedAt) / 1000) : 0
  const left = Math.min(SESSION_SECONDS, Math.max(0, SESSION_SECONDS - elapsed))
  const timeUp = left === 0
  useChime(timeUp) // « Son à la fin des chronos »

  async function run(action: () => Promise<void>) {
    if (working.current) return
    working.current = true
    setBusy(true)
    setError(undefined)
    try {
      await action()
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      working.current = false
      setBusy(false)
    }
  }

  /** A question as shown: its place among the questions planned, or a new try (R7). */
  function toAsk(question: QuestionToAsk, planned: number): Asked {
    const number = answered.length + 1
    const label = answered.includes(question.id)
      ? `Nouvel essai · ${question.subject}`
      : `Question ${number} sur ${Math.max(planned, number)} · ${question.subject}`
    return { question, label, shownAt: Date.now() }
  }

  const start = () =>
    run(async () => {
      setFullscreen(true)
      const queue = await startQueue()
      const started = { ...queue, startedAt: Date.now() }
      setSession(started)
      setNow(started.startedAt)
      const first = await nextQuestion(started.id)
      if (first) setPhase({ kind: 'question', asked: toAsk(first, started.planned) })
      else await end(started, 'done')
    })

  const answer = (given: Given) =>
    run(async () => {
      if (!session || phase.kind !== 'question') return
      const { asked } = phase
      const answered = await validated(session.id, asked, given)
      // The next question is read now: its button says when the queue is over.
      const next = await nextQuestion(session.id)
      const id = asked.question.id
      setAnswered((done) => (done.includes(id) ? done : [...done, id]))
      setResults((done) => [...done, resultOf(asked.question, answered)])
      setPhase({ kind: 'corrected', asked, answered, next })
    })

  const goOn = () =>
    run(async () => {
      if (!session || phase.kind !== 'corrected') return
      setResults(leaving) // an answer still graded is shown at the end (T6)
      if (phase.next === null) await end(session, 'done')
      else if (timeUp) await end(session, 'time')
      else setPhase({ kind: 'question', asked: toAsk(phase.next, session.planned) })
    })

  /** End the session, once its thoughts are planned or dropped (R17). */
  async function end(started: Started, ending: Ending) {
    const thoughts = await getThoughts(started.id)
    if (thoughts.length > 0) setPhase({ kind: 'sorting', thoughts, ending })
    else await close(started, ending)
  }

  async function close(started: Started, ending: Ending) {
    const { minimum_done } = await endSession(started.id, ending !== 'later')
    if (ending === 'later') {
      navigate('/accueil')
      return
    }
    const today = await getToday() // what is left comes back tomorrow, without backlog
    setPhase({ kind: 'ended', ending, rest: today.due, minimumDone: minimum_done })
  }

  const decide = (thought: Thought, plannedFor: string | null) =>
    run(async () => {
      if (!session || phase.kind !== 'sorting') return
      await decideThought(thought.id, plannedFor)
      const thoughts = phase.thoughts.filter((other) => other.id !== thought.id)
      if (thoughts.length > 0) setPhase({ ...phase, thoughts })
      else await close(session, phase.ending)
    })

  function later() {
    if (session) run(() => end(session, 'later'))
    else navigate('/accueil')
  }

  const minimum = day?.after_absence ?? false // after an absence, the minimum alone (R27)
  const due = day?.due ?? 0
  const total = session ? Math.max(session.planned, answered.length) : due
  const title = minimum
    ? 'Séance minimum · File du jour, environ 15 minutes'
    : notion
      ? 'Séance complète · File du jour, puis une notion'
      : 'Séance · File du jour'
  const last = phase.kind === 'corrected' && (phase.next === null || timeUp)
  const nextLabel = last
    ? minimum
      ? 'Terminer la séance'
      : 'Terminer la file du jour'
    : 'Question suivante'

  if (phase.kind === 'ended' && session) {
    const end = queueEnd(phase.ending, phase.rest, phase.minimumDone, minimum, notion)
    const sitting: Sitting = { sessions: [session.id], results }
    const home = (primary: boolean) => (
      <Link to="/accueil" className={`button ${primary ? 'primary' : 'ghost'}`}>
        Retour à l'accueil
      </Link>
    )
    // The sitting goes on in full screen: the notion does not ask for the box again.
    const go = (primary: boolean) => (
      <Link
        to="/notion"
        state={{ focused: true, sitting }}
        className={`button ${primary ? 'primary' : 'ghost'}`}
      >
        Continuer avec une notion
      </Link>
    )
    return (
      <div className="focus">
        <FocusHeader label={title} />
        <Bilan
          sitting={sitting}
          label={end.label}
          title={end.title}
          intro={end.text}
          actions={
            notion ? (
              <>
                {minimum ? go(false) : home(false)}
                {minimum ? home(true) : go(true)}
              </>
            ) : (
              home(true)
            )
          }
        />
      </div>
    )
  }

  return (
    <div className="focus">
      <FocusHeader
        label={title}
        action={
          phase.kind !== 'sorting' && (
            <button type="button" className="button ghost" disabled={busy} onClick={later}>
              {session ? 'Terminer plus tard' : "Retour à l'accueil"}
            </button>
          )
        }
      />
      <main className="focus-main">
        <section className="card session-card" aria-label="Séance">
          {error && <Notice>{error}</Notice>}
          {asking && timeUp && (
            <p className="time-up" role="status">
              <Icon name="timer" />
              <span>
                <strong>Temps écoulé.</strong> Termine cette question : les questions restantes
                reviendront demain, sans retard compté.
              </span>
            </p>
          )}
          {phase.kind === 'ready' &&
            day &&
            (due > 0 ? (
              <>
                <div className="statement">
                  <span className="label">Avant de commencer</span>
                  <h1>
                    {count(due, 'question')} à réviser, environ {day.due_minutes} minutes
                  </h1>
                </div>
                <p>
                  Réponds de mémoire, puis dis à quel point tu es sûr de toi. Une pensée te
                  distrait ? Appuie sur P : elle attendra la fin de la séance.
                </p>
                <AwayCheck busy={busy} onStart={start} />
              </>
            ) : (
              <NothingDue notion={notion} />
            ))}
          {session &&
            (phase.kind === 'question' || phase.kind === 'corrected') &&
            (phase.asked.question.exercise ? (
              <ExerciseCard
                key={phase.asked.shownAt}
                asked={phase.asked}
                answered={phase.kind === 'corrected' ? phase.answered : undefined}
                sessionId={session.id}
                busy={busy}
                nextLabel={nextLabel}
                onAnswer={answer}
                onGraded={(grading) => setResults((done) => withGrading(done, grading))}
                onClaimed={(answerId, claimId) =>
                  setResults((done) => withClaim(done, answerId, claimId))
                }
                onNext={goOn}
                onShowCourse={() => setCourse(phase.asked.question)}
              />
            ) : (
              <QuestionCard
                key={phase.asked.shownAt}
                asked={phase.asked}
                answered={phase.kind === 'corrected' ? phase.answered : undefined}
                sessionId={session.id}
                busy={busy}
                nextLabel={nextLabel}
                onAnswer={answer}
                onGraded={(grading) => setResults((done) => withGrading(done, grading))}
                onClaimed={(answerId, claimId) =>
                  setResults((done) => withClaim(done, answerId, claimId))
                }
                onNext={goOn}
                onShowCourse={() => setCourse(phase.asked.question)}
              />
            ))}
          {phase.kind === 'sorting' && (
            <ThoughtSorting thoughts={phase.thoughts} busy={busy} onDecide={decide} />
          )}
        </section>
        {day && (session || due > 0) && (
          <aside className="card session-side" aria-label="Chrono et progression">
            <span className="label">{minimum ? 'Séance minimum' : 'File du jour'}</span>
            <Chrono
              left={left}
              total={SESSION_SECONDS}
              label={left > 0 ? 'restantes sur 15 min' : 'temps écoulé'}
            />
            <Progress done={answered.length} total={total} />
            {session && asking && (
              <FocusTools
                sessionId={session.id}
                questionId={phase.kind === 'question' || phase.kind === 'corrected' ? phase.asked.question.id : null}
              />
            )}
          </aside>
        )}
      </main>
      {course && (
        <ReaderOverlay
          resourceId={course.resource_id}
          page={course.first_page}
          backLabel={course.exercise ? "Revenir à l'exercice" : 'Revenir à la question'}
          onClose={() => setCourse(undefined)}
        />
      )}
    </div>
  )
}

/** Nothing to review today: the session goes on with a new notion, if one is ready. */
function NothingDue({ notion }: { notion: NotionToStudy | null }) {
  return (
    <>
      <div className="statement">
        <span className="label">File du jour</span>
        <h1>Rien à réviser aujourd'hui</h1>
      </div>
      <p>
        {notion
          ? `Place à une notion nouvelle : ${notion.title}.`
          : "Aucune notion n'est prête pour l'instant : valide les notions d'un chapitre pour en étudier une."}
      </p>
      <div className="actions">
        {notion ? (
          <Link to="/notion" className="button primary">
            Continuer avec une notion
          </Link>
        ) : (
          <Link to="/matieres" className="button primary">
            Voir mes matières
          </Link>
        )}
      </div>
    </>
  )
}

/** The end of the queue, above its report: the questions left, the minimum of the
 *  day, and what can come next. */
function queueEnd(
  ending: Ending,
  rest: number, // the questions still due: they come back tomorrow (R12, R27)
  minimumDone: boolean,
  minimum: boolean,
  notion: NotionToStudy | null,
): { label: string; title: string; text: string } {
  const timeUp = ending === 'time'
  const back =
    rest > 0
      ? `${count(rest, 'question')} ${rest > 1 ? 'reviendront' : 'reviendra'} demain, sans retard compté. `
      : ''
  const reached = minimumDone ? 'Le minimum du jour est atteint' : ''
  if (minimum) {
    return {
      label: timeUp ? 'Temps écoulé' : 'Séance minimum terminée',
      title: reached || 'La séance est terminée',
      text: `${back}Tu peux t'arrêter là.${notion ? " Si tu as de l'élan, une notion te prend environ 30 minutes." : ''}`,
    }
  }
  return {
    label: timeUp ? 'Temps écoulé' : 'File du jour terminée',
    title: timeUp ? 'Le temps de la file du jour est écoulé' : 'La file du jour est faite',
    text:
      back +
      (reached && `${reached}${notion ? " : la suite de la séance, c'est une notion nouvelle." : '.'}`),
  }
}
