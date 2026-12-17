import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { type Exam, getExam, messageOf, startExam } from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { evaluationTitle, kindTitle, purpose } from '../../evaluations.ts'
import { count, daysUntil, duration, weekdayDate } from '../../format.ts'
import { setFullscreen } from '../../fullscreen.ts'
import { FocusHeader } from '../session/FocusHeader.tsx'
import '../session/SessionScreen.css'
import { Taking } from './Taking.tsx'
import './ExamScreen.css'

const READ_EVERY_MS = 3000 // how often a copy handed in is read, until it is graded

/** An evaluation, without the sidebar (R21): its intro, its timed taking in full
 *  screen, then the wait for Claude's grading (T8). */
export function ExamScreen() {
  const { evaluationId } = useParams()
  const id = Number(evaluationId)
  const [exam, setExam] = useState<Exam>()
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [atZero, setAtZero] = useState(false) // handed in by the clock

  useEffect(() => {
    getExam(id).then(setExam, (reason: unknown) => setError(messageOf(reason)))
  }, [id])

  // Taken in full screen; leaving the taking, or the screen, leaves it.
  const taking = exam?.state === 'started'
  useEffect(() => {
    setFullscreen(taking)
    return () => setFullscreen(false)
  }, [taking])

  // Handed in: read again until Claude has graded it.
  const waiting = exam?.state === 'handed_in'
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(() => {
      // Only a wait: a failed reading is tried again at the next turn.
      getExam(id).then((read) => read.state === 'graded' && setExam(read), () => {})
    }, READ_EVERY_MS)
    return () => clearInterval(timer)
  }, [id, waiting])

  async function start() {
    setFullscreen(true) // on the click: a browser refuses it later
    setBusy(true)
    setError(undefined)
    try {
      setExam(await startExam(id))
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="focus">
      <FocusHeader
        label={exam ? `Évaluation · ${evaluationTitle(exam)}` : 'Évaluation'}
        action={
          taking && (
            <span className="label exam-closed">
              <Icon name="lock" size={16} />
              Cours et assistant fermés pendant l'évaluation
            </span>
          )
        }
      />
      {error && (
        <div className="exam-alone">
          <Notice>{error}</Notice>
        </div>
      )}
      {exam && (exam.state === 'composing' || exam.state === 'ready') && (
        <Intro exam={exam} busy={busy} onStart={() => void start()} />
      )}
      {exam && taking && (
        <Taking
          exam={exam}
          onHandedIn={(handedIn, byTheClock) => {
            setAtZero(byTheClock)
            setExam(handedIn)
          }}
        />
      )}
      {exam && (exam.state === 'handed_in' || exam.state === 'graded') && (
        <HandedIn exam={exam} atZero={atZero} />
      )}
    </div>
  )
}

/** Before the start: what it is on, how it is taken; it starts from its day. */
function Intro({ exam, busy, onStart }: { exam: Exam; busy: boolean; onStart: () => void }) {
  const open = exam.state === 'ready' && daysUntil(exam.day) <= 0
  return (
    <main className="card exam-alone exam-intro">
      <span className="label">{kindTitle(exam)}</span>
      <h1>{exam.kind === 'chapter' ? exam.chapter_title : exam.subject}</h1>
      <p>Cette évaluation vérifie ce que tu sais faire sans aide. {purpose(exam)}</p>
      {exam.early && (
        <p>
          Ton programme n'était pas fini quand elle a été préparée : elle ne porte que sur les
          notions déjà étudiées.
        </p>
      )}
      <ul>
        {exam.state === 'ready' && <li>{questionsLine(exam)}</li>}
        <li>
          {duration(exam.minutes)}, chronométrée. À zéro, ta copie est rendue automatiquement,
          même si l'app est fermée.
        </li>
        <li>Ni cours, ni assistant, ni correction avant la fin.</li>
        <li>
          Tu indiques ta confiance à chaque réponse, et tu peux revenir sur une question avant de
          rendre.
        </li>
      </ul>
      <div className="actions">
        <button type="button" className="button primary" disabled={!open || busy} onClick={onStart}>
          Commencer
        </button>
        <Link to="/evaluations" className="button ghost">
          Plus tard
        </Link>
      </div>
      {!open && (
        <span className="hint">
          {exam.state === 'composing'
            ? 'Claude prépare encore ses questions.'
            : `Disponible le ${weekdayDate(exam.day)}.`}
        </span>
      )}
    </main>
  )
}

/** "8 questions jamais vues, dont un problème noté sur 4 points." */
function questionsLine(exam: Exam): string {
  const questions = count(exam.count, 'question jamais vue', 'questions jamais vues')
  if (!exam.practical) return `${questions}.`
  const part = exam.kind === 'chapter' ? 'un problème noté' : 'une épreuve pratique notée'
  return `${questions}, dont ${part} sur ${count(exam.practical_points, 'point')}.`
}

/** Handed in: Claude grades the copy in the background, then its result can be read. */
function HandedIn({ exam, atZero }: { exam: Exam; atZero: boolean }) {
  const graded = exam.state === 'graded'
  return (
    <main className="card exam-alone exam-intro">
      {atZero && (
        <p className="time-up" role="status">
          <Icon name="timer" />
          <span>
            <strong>Temps écoulé.</strong> Ta copie a été rendue automatiquement.
          </span>
        </p>
      )}
      <span className="label">{kindTitle(exam)}</span>
      <h1>{graded ? 'Ta copie est corrigée' : 'Copie rendue'}</h1>
      {graded ? (
        <p>Ta note et la correction de chaque question sont prêtes.</p>
      ) : (
        <>
          <p>
            Claude corrige ta copie en arrière-plan. Tu peux fermer cette page : le résultat
            t'attendra dans Évaluations.
          </p>
          <p className="grading-wait" role="status">
            <span className="wait-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            Correction en attente
          </p>
        </>
      )}
      <div className="actions">
        {graded && (
          <Link to={`/evaluations/${exam.id}/resultat`} className="button primary">
            Voir le résultat
          </Link>
        )}
        <Link to="/evaluations" className="button ghost">
          Retour aux évaluations
        </Link>
      </div>
    </main>
  )
}
