import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  getToday,
  listEvaluations,
  messageOf,
  type Today,
  type UpcomingEvaluation,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { evaluationTitle, nextEvaluation, purpose } from '../../evaluations.ts'
import { dayAndMonth, dayLabel, dayToCome, duration } from '../../format.ts'
import './HomeScreen.css'

/** Accueil: the day, the button that starts the session, and the next evaluation.
 *  Only what exists is shown: the programme of the evening and charts come later. */
export function HomeScreen() {
  const [day, setDay] = useState<Today>()
  const [next, setNext] = useState<UpcomingEvaluation>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    getToday().then(setDay, (reason: unknown) => setError(messageOf(reason)))
    // Only a card: if the evaluations cannot be read, Accueil shows none.
    listEvaluations().then((evaluations) => setNext(nextEvaluation(evaluations)), () => {})
  }, [])

  const now = new Date()
  return (
    <>
      <PageHeader
        label={dayLabel(now)}
        title={now.getHours() < 18 ? 'Bonjour' : 'Bonsoir'}
        action={
          <Link to="/session" className="button primary">
            <Icon name="session" size={16} />
            {day?.after_absence ? 'Commencer la session minimum' : 'Commencer la session'}
          </Link>
        }
      />
      {error && <Notice>{error}</Notice>}
      {day && (
        <div className="key-figures">
          <KeyFigure
            label="À réviser aujourd'hui"
            value={day.due}
            unit={day.due < 2 ? 'question' : 'questions'}
            context={
              day.due > 0
                ? `environ ${day.due_minutes} minutes`
                : 'rien à réviser : place à une notion nouvelle'
            }
          />
          <KeyFigure label="Jours réussis" value={day.successful_days} context={dayContext(day)} />
        </div>
      )}
      {next && <NextEvaluation evaluation={next} />}
    </>
  )
}

/** The next evaluation: its day first, then how it is taken and what it is for. */
function NextEvaluation({ evaluation }: { evaluation: UpcomingEvaluation }) {
  const [dayOfMonth, month] = dayAndMonth(evaluation.day)
  const when = dayToCome(evaluation.day)
  const taking = `${duration(evaluation.minutes)}, chronométrée, sans le cours.`
  return (
    <section className="card home-evaluation">
      <h2>Prochaine évaluation</h2>
      <span className="label">{evaluationTitle(evaluation, false)}</span>
      <span className="home-evaluation-date mono">
        <span className="home-evaluation-day">{dayOfMonth}</span>
        <span className="home-evaluation-month">{month}</span>
      </span>
      <span>
        {evaluation.started
          ? 'Commencée : le temps court, même app fermée.'
          : `${when.charAt(0).toUpperCase()}${when.slice(1)}. ${taking}`}
      </span>
      <span className="hint">{purpose(evaluation)}</span>
      <Link to="/evaluations" className="button ghost home-evaluation-link">
        Voir les évaluations
      </Link>
    </section>
  )
}

/** One line under the successful days: never a count of days missed (R26, R27). */
function dayContext(day: Today): string {
  if (day.minimum_done) return 'Le minimum du jour est fait.'
  if (day.after_absence) return "Content de te revoir : aujourd'hui, la session minimum suffit."
  if (day.missed_yesterday) {
    return "Pas de session hier : 15 minutes aujourd'hui suffisent pour garder le rythme."
  }
  return 'Un jour est réussi dès que le minimum du jour est fait.'
}
