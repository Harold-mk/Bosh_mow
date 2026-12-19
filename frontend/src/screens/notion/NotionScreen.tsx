import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import {
  decideThought,
  endSession,
  getNextNotion,
  getNotion,
  getNotionPages,
  getThoughts,
  messageOf,
  type NotionSession,
  type NotionToStudy,
  type PageText,
  type QuestionToAsk,
  startNotion,
  type Thought,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { French, OriginalToggle, useFrench, useShown } from '../../french.tsx'
import { setFullscreen } from '../../fullscreen.ts'
import { useChime } from '../../sound.ts'
import { AwayCheck } from '../session/AwayCheck.tsx'
import { Bilan, type Sitting } from '../session/Bilan.tsx'
import { Chrono } from '../session/Chrono.tsx'
import { ExerciseCard } from '../session/ExerciseCard.tsx'
import { FocusHeader } from '../session/FocusHeader.tsx'
import { FocusTools } from '../session/FocusTools.tsx'
import {
  type Answered,
  type Asked,
  type Given,
  QuestionCard,
  validated,
} from '../session/QuestionCard.tsx'
import {
  leaving,
  type Result,
  Review,
  resultOf,
  withClaim,
  withGrading,
} from '../session/Review.tsx'
import '../session/SessionScreen.css'
import { ThoughtSorting } from '../session/ThoughtSorting.tsx'
import { ReaderOverlay } from '../reader/ReaderOverlay.tsx'
import './NotionScreen.css'

/** The steps of a new notion (R13, R14), with their time. */
type Step = 'warmup' | 'pretest' | 'reading' | 'test' | 'exercise' | 'pause'
type AskingStep = 'warmup' | 'pretest' | 'test' | 'exercise'

const STEPS: Record<Step, { name: string; seconds: number }> = {
  warmup: { name: 'Échauffement', seconds: 3 * 60 },
  pretest: { name: 'Prétest', seconds: 2 * 60 },
  reading: { name: 'Lecture', seconds: 10 * 60 },
  test: { name: 'Test', seconds: 5 * 60 }, // 5 questions, the "why?" one written
  exercise: { name: 'Exercice', seconds: 8 * 60 }, // worked example, completion, solo
  pause: { name: 'Pause', seconds: 5 * 60 }, // R15
}
// Then the end, and the pause.
const ORDER = ['warmup', 'pretest', 'reading', 'test', 'exercise'] as const

/** What the banner says when the time of a step is up. */
const TIME_UP: Record<Exclude<Step, 'pause'>, [string, string]> = {
  warmup: ['Temps écoulé.', 'Termine ta réponse, puis on passe au prétest.'],
  pretest: ['Temps écoulé.', "Pas besoin d'avoir tout deviné : passe à la lecture."],
  reading: ['Temps de lecture écoulé.', 'On passe au test.'],
  test: ['Temps écoulé.', 'Termine le test à ton rythme : il ne se saute pas.'],
  exercise: [
    'Temps écoulé.',
    "Termine l'étape en cours : les étapes restantes reviendront en révision.",
  ],
}

type Phase =
  | { kind: 'loading' }
  | { kind: 'none' } // no notion has its questions yet
  | { kind: 'ready'; notion: NotionToStudy } // R16: the box to tick, then Commencer
  | { kind: 'question'; step: AskingStep; index: number; asked: Asked; answered?: Answered }
  | { kind: 'reading' }
  | { kind: 'sorting'; thoughts: Thought[]; ending: 'done' | 'later' } // R17
  | { kind: 'pause'; next: NotionToStudy | null } // R15
  | { kind: 'report' } // the Bilan of the sitting

/** A pretest answered: its correction waits for the reading. */
type Pretested = { question: QuestionToAsk; answered: Answered }

/** Notion: a new notion in full screen, as the queue (R16). A question already
 *  succeeded to warm up (R15), the pretests, the guided reading of its pages, then the
 *  test, whose answers enter the reviews (R13); its exercises: a worked example, a
 *  problem to complete and one to solve alone (R14); a pause of 5 minutes, after which
 *  the next notion starts (R15). */
export function NotionScreen() {
  const navigate = useNavigate()
  const { notionId } = useParams()
  // Coming from the end of the queue, the session already runs in full screen.
  const arriving = useLocation().state as { focused?: boolean; sitting?: Sitting } | null
  const focused = arriving?.focused ?? false
  // The sitting so far: its sessions, and its answers for the review at its end.
  const [sessions, setSessions] = useState<number[]>(() => arriving?.sitting?.sessions ?? [])
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' })
  const [study, setStudy] = useState<NotionSession>()
  const [pages, setPages] = useState<PageText[]>([])
  const [pretested, setPretested] = useState<Pretested[]>([])
  const [results, setResults] = useState<Result[]>(() => arriving?.sitting?.results ?? [])
  const [from, setFrom] = useState(0) // where the answers of the notion begin (R10)
  const [rank, setRank] = useState(0) // notions begun on this screen
  const [step, setStep] = useState<Step>('pretest')
  const [stepStart, setStepStart] = useState(() => Date.now())
  const [now, setNow] = useState(() => Date.now())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  // Pages open in the reader, over the notion: from a correction, or from the reading.
  // The course opened over a step; without the assistant over a pretest or a test (R34).
  const [course, setCourse] = useState<{
    resourceId: number
    page: number
    back: string
    assistant: boolean
  }>()
  const working = useRef(false) // a call is on its way: another one is not sent
  const loaded = useRef(false) // read once, even when React runs the effects twice

  useEffect(() => {
    if (loaded.current) return
    loaded.current = true
    const read = notionId ? getNotion(Number(notionId)) : getNextNotion()
    read.then(
      (notion) => {
        if (!notion) setPhase({ kind: 'none' })
        else if (focused) begin(notion)
        else setPhase({ kind: 'ready', notion })
      },
      (reason: unknown) => setError(messageOf(reason)),
    )
  }, [])
  useEffect(() => () => setFullscreen(false), []) // leaving the screen leaves the full screen

  // Each step has its clock; the reading hides its text when its time is up.
  const timed = phase.kind === 'question' || phase.kind === 'reading' || phase.kind === 'pause'
  useEffect(() => {
    if (!timed) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [timed])
  const total = STEPS[step].seconds
  const left = Math.min(total, Math.max(0, total - Math.floor((now - stepStart) / 1000)))
  const timeUp = left === 0
  useChime(timeUp) // a step or the pause ends: « Son à la fin des chronos »

  // R15: at the end of the pause, the next notion starts, with its question of reprise.
  useEffect(() => {
    if (phase.kind === 'pause' && timeUp && phase.next) begin(phase.next)
  }, [phase, timeUp])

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

  const begin = (notion: NotionToStudy) =>
    run(async () => {
      setFullscreen(true)
      const started = await startNotion(notion.id)
      setPages(await getNotionPages(notion.id))
      setStudy(started)
      setPretested([])
      setFrom(results.length)
      setRank((n) => n + 1)
      await enter(started, 'warmup')
    })

  /** Show a step from its start; a step without questions is passed. */
  async function enter(started: NotionSession, next: (typeof ORDER)[number]) {
    if (next !== 'reading' && questionsOf(started, next).length === 0) {
      await after(started, next)
      return
    }
    const at = Date.now()
    setStep(next)
    setStepStart(at)
    setNow(at)
    if (next === 'reading') setPhase({ kind: 'reading' })
    else setPhase({ kind: 'question', step: next, index: 0, asked: toAsk(started, next, 0) })
  }

  /** What follows a step: the next one, or the end of the notion after the test. */
  async function after(started: NotionSession, current: (typeof ORDER)[number]) {
    const next = ORDER[ORDER.indexOf(current) + 1]
    if (next) await enter(started, next)
    else await end(started, 'done')
  }

  const answer = (given: Given) =>
    run(async () => {
      if (!study || phase.kind !== 'question') return
      const { asked } = phase
      const answered = await validated(study.session_id, asked, given)
      if (phase.step === 'pretest') {
        setPretested((done) => [...done, { question: asked.question, answered }])
      } else {
        setResults((done) => [...done, resultOf(asked.question, answered)])
      }
      setPhase({ ...phase, answered })
    })

  const goOn = () =>
    run(async () => {
      if (!study || phase.kind !== 'question') return
      setResults(leaving) // an answer still graded is shown at the end (T6)
      const index = phase.index + 1
      // Time up, the exercises left come back in the reviews: the solo problems.
      const stopped = phase.step === 'exercise' && timeUp
      if (index < questionsOf(study, phase.step).length && !stopped) {
        setPhase({ kind: 'question', step: phase.step, index, asked: toAsk(study, phase.step, index) })
      } else {
        await after(study, phase.step)
      }
    })

  /** End the notion, once its thoughts are planned or dropped (R17). */
  async function end(started: NotionSession, ending: 'done' | 'later') {
    const thoughts = await getThoughts(started.session_id)
    if (thoughts.length > 0) setPhase({ kind: 'sorting', thoughts, ending })
    else await close(started, ending)
  }

  async function close(started: NotionSession, ending: 'done' | 'later') {
    await endSession(started.session_id, ending === 'done') // done: the notion is studied
    setSessions((done) => [...done, started.session_id])
    if (ending === 'later') {
      navigate('/accueil')
      return
    }
    const next = await getNextNotion()
    const at = Date.now()
    setStep('pause')
    setStepStart(at)
    setNow(at)
    setPhase({ kind: 'pause', next })
  }

  const decide = (thought: Thought, plannedFor: string | null) =>
    run(async () => {
      if (!study || phase.kind !== 'sorting') return
      await decideThought(thought.id, plannedFor)
      const thoughts = phase.thoughts.filter((other) => other.id !== thought.id)
      if (thoughts.length > 0) setPhase({ ...phase, thoughts })
      else await close(study, phase.ending)
    })

  const open = phase.kind === 'question' || phase.kind === 'reading' // a session runs
  function later() {
    if (study && open) run(() => end(study, 'later'))
    else navigate('/accueil')
  }

  const shown = study?.notion ?? (phase.kind === 'ready' ? phase.notion : undefined)
  const title = shown
    ? `Séance · Notion ${Math.max(rank, 1)} · ${shown.subject}, ${shown.title}`
    : 'Séance · Notion'
  const steps: Step[] = [
    ...(study?.warmup ? (['warmup'] as const) : []),
    'pretest',
    'reading',
    'test',
    ...(study?.exercises.length ? (['exercise'] as const) : []),
    'pause',
  ]
  const current = steps.indexOf(step)

  if (phase.kind === 'report') {
    return (
      <div className="focus">
        <FocusHeader label="Séance terminée" />
        <Bilan
          sitting={{ sessions, results }}
          label="Bilan de session"
          title="Séance terminée"
          actions={
            <Link to="/accueil" className="button primary">
              Retour à l'accueil
            </Link>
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
              {open ? 'Terminer plus tard' : "Retour à l'accueil"}
            </button>
          )
        }
      />
      <main className="focus-main">
        <section
          className={`card session-card${phase.kind === 'reading' ? ' reading' : ''}`}
          aria-label={STEPS[step].name}
        >
          {error && <Notice>{error}</Notice>}
          {(phase.kind === 'question' || phase.kind === 'reading') && timeUp && step !== 'pause' && (
            <p className="time-up" role="status">
              <Icon name="timer" />
              <span>
                <strong>{TIME_UP[step][0]}</strong> {TIME_UP[step][1]}
              </span>
            </p>
          )}
          {phase.kind === 'none' && (
            <>
              <div className="statement">
                <span className="label">Notion</span>
                <h1>Aucune notion n'est prête</h1>
              </div>
              <p>
                Valide les notions d'un chapitre : Claude écrit leurs questions, puis tu pourras
                les étudier.
              </p>
              <div className="actions">
                <Link to="/matieres" className="button primary">
                  Voir mes matières
                </Link>
              </div>
            </>
          )}
          {phase.kind === 'ready' && (
            <>
              <div className="statement">
                <span className="label">Avant de commencer · {phase.notion.subject}</span>
                <h1>{phase.notion.title}</h1>
              </div>
              <p>
                {phase.notion.summary} Prétest, lecture de 10 minutes au plus, test, puis
                exercices : une demi-heure environ.
              </p>
              <AwayCheck busy={busy} onStart={() => begin(phase.notion)} />
            </>
          )}
          {phase.kind === 'question' && study && phase.step === 'exercise' && (
            <ExerciseCard
              key={phase.asked.shownAt}
              asked={phase.asked}
              answered={phase.answered}
              tabs={study.exercises}
              sessionId={study.session_id}
              busy={busy}
              nextLabel={nextLabel(study, phase.step, phase.index, timeUp)}
              onAnswer={answer}
              onGraded={(grading) => setResults((done) => withGrading(done, grading))}
              onClaimed={(answerId, claimId) =>
                setResults((done) => withClaim(done, answerId, claimId))
              }
              onNext={goOn}
              onShowCourse={() =>
                setCourse({
                  resourceId: phase.asked.question.resource_id,
                  page: phase.asked.question.first_page,
                  back: "Revenir à l'exercice",
                  assistant: true,
                })
              }
            />
          )}
          {phase.kind === 'question' && study && phase.step !== 'exercise' && (
            <>
              <QuestionCard
                key={phase.asked.shownAt}
                asked={phase.asked}
                answered={phase.answered}
                reveal={phase.step !== 'pretest'}
                note={
                  phase.step === 'pretest'
                    ? 'QCM · ta réponse est notée, la correction viendra avec ta lecture'
                    : undefined
                }
                sessionId={study.session_id}
                busy={busy}
                nextLabel={nextLabel(study, phase.step, phase.index, timeUp)}
                onAnswer={answer}
                onGraded={(grading) => setResults((done) => withGrading(done, grading))}
                onClaimed={(answerId, claimId) =>
                  setResults((done) => withClaim(done, answerId, claimId))
                }
                onNext={goOn}
                onShowCourse={() =>
                  setCourse({
                    resourceId: phase.asked.question.resource_id,
                    page: phase.asked.question.first_page,
                    back: 'Revenir à la question',
                    assistant: phase.step !== 'pretest' && phase.step !== 'test',
                  })
                }
              />
              {phase.step === 'pretest' && timeUp && !phase.answered && (
                <div className="actions">
                  <button
                    type="button"
                    className="button ghost"
                    disabled={busy}
                    onClick={() => run(() => enter(study, 'reading'))}
                  >
                    Passer à la lecture
                  </button>
                </div>
              )}
            </>
          )}
          {phase.kind === 'reading' && study && (
            <Reading
              pretested={pretested}
              pages={pages}
              hidden={timeUp}
              busy={busy}
              onDone={() => run(() => after(study, 'reading'))}
              onOpen={() =>
                setCourse({
                  resourceId: study.notion.resource_id,
                  page: study.notion.first_page,
                  back: 'Revenir à la lecture',
                  assistant: true,
                })
              }
            />
          )}
          {phase.kind === 'sorting' && (
            <ThoughtSorting thoughts={phase.thoughts} busy={busy} onDecide={decide} />
          )}
          {phase.kind === 'pause' && (
            <Pause
              next={phase.next}
              results={results.slice(from)}
              busy={busy}
              onShorten={() => phase.next && begin(phase.next)}
              onStop={() => setPhase({ kind: 'report' })}
            />
          )}
        </section>
        {study && (
          <aside className="card session-side" aria-label="Chrono et étapes">
            <span className="label">
              Étape {current + 1} sur {steps.length} · {STEPS[step].name}
            </span>
            <div className="step-dots" aria-hidden="true">
              {steps.map((name, k) => (
                <span key={name} className={stage(k, current)} />
              ))}
            </div>
            <Chrono
              left={left}
              total={total}
              label={left > 0 ? 'restantes' : step === 'pause' ? 'pause terminée' : 'temps écoulé'}
            />
            <ol className="step-list">
              {steps.map((name, k) => (
                <li key={name} className={stage(k, current)}>
                  <span className="step-dot" />
                  <span>{STEPS[name].name}</span>
                  <span className="mono">{STEPS[name].seconds / 60} min</span>
                </li>
              ))}
            </ol>
            {open && (
              <FocusTools
                sessionId={study.session_id}
                questionId={phase.kind === 'question' ? phase.asked.question.id : null}
              />
            )}
          </aside>
        )}
      </main>
      {course && (
        <ReaderOverlay
          resourceId={course.resourceId}
          page={course.page}
          backLabel={course.back}
          assistant={course.assistant}
          onClose={() => setCourse(undefined)}
        />
      )}
    </div>
  )
}

function questionsOf(started: NotionSession, step: AskingStep): QuestionToAsk[] {
  if (step === 'warmup') return started.warmup ? [started.warmup] : []
  if (step === 'pretest') return started.pretests
  return step === 'test' ? started.tests : started.exercises
}

function toAsk(started: NotionSession, step: AskingStep, index: number): Asked {
  const questions = questionsOf(started, step)
  const label = {
    warmup: 'Échauffement · une question déjà réussie',
    pretest: `Prétest ${index + 1} sur ${questions.length} · avant de lire`,
    test: `Test ${index + 1} sur ${questions.length} · ${started.notion.title}`,
    exercise: `Exercice ${index + 1} sur ${questions.length} · ${started.notion.title}`,
  }[step]
  return { question: questions[index], label, shownAt: Date.now() }
}

/** The button after a question: the next one, or what follows its step. Once the time
 *  of the exercises is up, the one in progress is the last (mockup). */
function nextLabel(
  started: NotionSession,
  step: AskingStep,
  index: number,
  timeUp: boolean,
): string {
  const last = index + 1 >= questionsOf(started, step).length
  if (step === 'exercise') return last || timeUp ? 'Passer à la pause' : 'Étape suivante'
  if (!last) return 'Question suivante'
  if (step === 'warmup') return 'Passer au prétest'
  if (step === 'pretest') return 'Commencer la lecture'
  return started.exercises.length > 0 ? "Passer à l'exercice" : 'Terminer la notion'
}

/** A step before the current one is done; those after it are to come. */
function stage(k: number, current: number): string | undefined {
  if (k < current) return 'done'
  return k === current ? 'current' : undefined
}

type ReadingProps = {
  pretested: Pretested[]
  pages: PageText[]
  hidden: boolean // the time is up: the answers are looked for from memory
  busy: boolean
  onDone: () => void
  onOpen: () => void // the pages in the reader, as they are
}

/** The guided reading: what to look for, then the pages of the notion, at most 10
 *  minutes. The pages are shown as their text; the reader shows them as they are,
 *  until the time is up: then the answers are looked for from memory. */
function Reading({ pretested, pages, hidden, busy, onDone, onOpen }: ReadingProps) {
  // The French of the pretests and of their options (T9).
  const shown = useFrench(
    pretested.flatMap(({ question }) => [
      question.statement,
      ...question.options.map((option) => option.text),
    ]),
  )
  return (
    <>
      <span className="label">Lecture guidée · 10 minutes au plus</span>
      {pretested.length > 0 && (
        <French.Provider value={shown}>
          <div
            className={
              shown.waiting(...pretested.map(({ question }) => question.statement))
                ? 'reading-goals translating'
                : 'reading-goals'
            }
          >
            <div className="reading-goals-head">
              <span className="label">Cherche les réponses à tes questions du prétest</span>
              <OriginalToggle shown={shown} />
            </div>
            <ul>
              {pretested.map(({ question, answered }) => (
                <li key={question.id}>
                  <span lang={shown.lang(question.statement)}>
                    {shown.text(question.statement)}
                  </span>
                  <PretestCheck question={question} answered={answered} />
                </li>
              ))}
            </ul>
          </div>
        </French.Provider>
      )}
      {/* Only the pages scroll: what to look for and the way on stay in view. */}
      <div className="reading-pages">
      {hidden ? (
        <div className="reading-hidden">
          <span className="reading-hidden-title">Le texte est masqué</span>
          <span>
            C'est en cherchant les réponses de mémoire que tu retiens, pas en relisant. Tu
            pourras revenir au cours après le test.
          </span>
        </div>
      ) : (
        pages.map((page) => (
          <article key={page.number} className="course-page" aria-label={`Page ${page.number}`}>
            {page.text.trim() && <p className="course-text">{page.text.trim()}</p>}
            {page.description && (
              <p className="course-description">
                <strong>Ce que montre la page.</strong> {page.description}
              </p>
            )}
            <p className="course-number">{page.number}</p>
          </article>
        ))
      )}
      </div>
      <div className="actions">
        <button type="button" className="button primary" disabled={busy} onClick={onDone}>
          J'ai lu, passer au test
        </button>
        {!hidden && (
          <button type="button" className="button ghost" onClick={onOpen}>
            Ouvrir dans le lecteur
          </button>
        )}
      </div>
    </>
  )
}

/** The correction of a pretest, folded: to look at once the answer is found. */
function PretestCheck({ question, answered }: Pretested) {
  const shown = useShown()
  const { chosen, correction } = answered
  if (!correction) return null // a pretest is an MCQ, graded at once
  const right = question.options.find((option) => option.number === correction.correct_option)
  const verdict = correction.correct
    ? 'Tu avais vu juste.'
    : chosen === null
      ? "Tu n'avais pas d'idée : c'est normal avant de lire."
      : "Ta réponse n'était pas la bonne : c'est normal avant de lire."
  return (
    <details className="detail">
      <summary>Vérifier</summary>
      {verdict} Bonne réponse :{' '}
      <span lang={shown.lang(right?.text ?? '')}>{shown.text(right?.text ?? '')}</span>.{' '}
      {correction.explanations[(correction.correct_option ?? 0) - 1]}
    </details>
  )
}

type PauseProps = {
  next: NotionToStudy | null
  results: Result[] // the answers of the notion, reviewed (R10)
  busy: boolean
  onShorten: () => void
  onStop: () => void
}

/** R15: a fixed pause of 5 minutes, after the questions of the notion to review; the
 *  next notion starts when it ends. */
function Pause({ next, results, busy, onShorten, onStop }: PauseProps) {
  return (
    <div className="ended">
      <span className="label">Pause fixe</span>
      <h1>Pause de 5 minutes</h1>
      <p className="pause-text">
        La notion est terminée. Profite de la pause pour laisser ton cerveau consolider ce que
        tu viens d'apprendre.
      </p>
      <Review results={results} />
      <ul className="pause-tips">
        <li>Lève-toi, bois de l'eau, regarde au loin.</li>
        <li>Laisse le téléphone de côté : c'est lui qui transforme 5 minutes en 30.</li>
      </ul>
      <div className="next-box">
        <span className="label">Ensuite</span>
        {next
          ? `${next.subject} · ${next.title}. Elle commence à la fin du compte à rebours.`
          : "Aucune autre notion n'est prête : la séance peut s'arrêter là."}
      </div>
      <div className="actions">
        {next ? (
          <>
            <button type="button" className="button secondary" disabled={busy} onClick={onShorten}>
              Écourter la pause
            </button>
            <button type="button" className="button ghost" onClick={onStop}>
              Terminer la session
            </button>
          </>
        ) : (
          <button type="button" className="button primary" onClick={onStop}>
            Terminer la session
          </button>
        )}
      </div>
    </div>
  )
}
