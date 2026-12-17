import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  type DueView,
  type Evening,
  getPlanning,
  getSessionReport,
  messageOf,
  type SessionReport,
} from '../../api.ts'
import { Calibration } from '../../components/Calibration.tsx'
import { DotBar } from '../../components/DotBar.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { Notice } from '../../components/Notice.tsx'
import { addDays, count, daysUntil, isoDay, timeFigure, weekdayDate } from '../../format.ts'
import { clock, eveningSentence } from '../../planning.ts'
import { MINIMUM_MINUTES } from '../../study.ts'
import './Bilan.css'
import { type Result, Review } from './Review.tsx'

/** A sitting: the daily queue, then the notions chained after it. Its answers are kept
 *  on the screen, for the review at its end; its sessions are read on the server. */
export type Sitting = { sessions: number[]; results: Result[] }

type Props = {
  sitting: Sitting
  label: string
  title: string
  intro?: string // what comes next
  actions: ReactNode
}

/** The report of a sitting, after the Bilan mockup: its time and answers, the minimum
 *  of the day (R26), the questions to review, the mistakes made while sure first (R10),
 *  the test of each notion studied, the calibration (R6), when its questions come back
 *  and the next session (R36). Its thoughts were already sorted (R17). */
export function Bilan({ sitting, label, title, intro, actions }: Props) {
  const [report, setReport] = useState<SessionReport>()
  const [error, setError] = useState<string>()
  const [tomorrow, setTomorrow] = useState<Evening>()
  const ids = sitting.sessions.join(',')

  useEffect(() => {
    const day = addDays(isoDay(new Date()), 1)
    // Only a card: if the planning cannot be read, the report goes without it.
    getPlanning(day, day).then(([evening]) => setTomorrow(evening), () => {})
  }, [])

  useEffect(() => {
    getSessionReport(sitting.sessions).then(setReport, (reason: unknown) =>
      setError(messageOf(reason)),
    )
  }, [ids])

  return (
    <main className="focus-main bilan">
      <div className="bilan-head">
        <div className="bilan-titles">
          <span className="label">{label}</span>
          <h1>{title}</h1>
          {intro && <p>{intro}</p>}
          {report && report.wanderings > 0 && (
            <p className="hint">
              {count(report.wanderings, 'décrochage signalé', 'décrochages signalés')} pendant
              la séance.
            </p>
          )}
        </div>
        <div className="actions">{actions}</div>
      </div>
      {error && <Notice>{error}</Notice>}
      {report && <Figures report={report} />}
      <div className="bilan-row">
        <section className="card bilan-review">
          <Review results={sitting.results} />
        </section>
        {report && report.notions.length > 0 && <Notions notions={report.notions} />}
      </div>
      {report && (
        <div className="bilan-row">
          <Calibration lines={report.calibration} counted />
          <NextReviews dues={report.next_reviews} />
          {tomorrow && <NextSession evening={tomorrow} />}
        </div>
      )}
    </main>
  )
}

function Figures({ report }: { report: SessionReport }) {
  const [time, unit] = timeFigure(report.minutes)
  const parts = [
    report.queue_answers > 0 ? 'File du jour' : '',
    report.notions.length > 0 ? count(report.notions.length, 'notion') : '',
  ].filter(Boolean)
  const questions = [
    report.queue_answers > 0 ? `${report.queue_answers} dans la file du jour` : '',
    report.notion_answers > 0 ? `${report.notion_answers} dans les notions` : '',
  ].filter(Boolean)
  const { answers } = report
  return (
    <div className="key-figures fill">
      <KeyFigure label="Temps de travail" value={time} unit={unit} context={parts.join(' et ')} />
      <KeyFigure label="Questions" value={answers.given} context={questions.join(', ')} />
      <KeyFigure
        label="Réponses justes"
        value={answers.given ? answers.percent : '—'}
        unit={answers.given ? '%' : undefined}
        context={`${answers.right} sur ${answers.given}`}
      />
      <KeyFigure
        label="Minimum du jour"
        value={report.today_minutes}
        unit={`/ ${MINIMUM_MINUTES} min`}
        context={
          report.minimum_done
            ? `Atteint · ${count(report.successful_days, 'jour réussi', 'jours réussis')} au total`
            : 'Pas encore atteint : il se fait avec la file du jour'
        }
      >
        <DotBar percent={Math.min(100, (report.today_minutes / MINIMUM_MINUTES) * 100)} />
      </KeyFigure>
    </div>
  )
}

/** Notions étudiées: the test of each, its pretests aside. */
function Notions({ notions }: { notions: SessionReport['notions'] }) {
  return (
    <section className="card bilan-notions">
      <div className="bilan-section-head">
        <h2>Notions étudiées</h2>
        <span className="hint">résultat du test</span>
      </div>
      {notions.map((notion) => (
        <div key={notion.id} className="bilan-notion">
          <div className="bilan-notion-line">
            <span className="bilan-notion-name">
              <span className="hint">
                {notion.subject} · {notion.chapter_number}.{notion.number}
              </span>
              <span>{notion.title}</span>
            </span>
            <span className="mono">
              {notion.test.given ? `${notion.test.right} / ${notion.test.given}` : '—'}
            </span>
          </div>
          <DotBar percent={notion.test.percent} />
        </div>
      ))}
    </section>
  )
}

/** Prochaines révisions: when the questions of the sitting come back. */
function NextReviews({ dues }: { dues: DueView[] }) {
  const total = dues.reduce((sum, due) => sum + due.count, 0)
  return (
    <section className="card bilan-next">
      <div className="bilan-section-head">
        <h2>Prochaines révisions</h2>
        <span className="hint">
          {count(total, 'question reprogrammée', 'questions reprogrammées')}
        </span>
      </div>
      <ul>
        {dues.map((due) => (
          <li key={`${due.day ?? ''}-${due.weeks ?? ''}`}>
            <span className="mono">{whenOf(due)}</span>
            <span>
              {count(due.count, 'question')}
              {due.priority > 0 && `, dont ${due.priority} à retenir en priorité`}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Prochaine séance: tomorrow's evening, as the planning has it. */
function NextSession({ evening }: { evening: Evening }) {
  return (
    <section className="card bilan-session">
      <h2>Prochaine séance</h2>
      <span className="bilan-session-when">
        <span className="mono">{clock(evening.slots[0].start)}</span>
        <span>demain</span>
      </span>
      <p>{eveningSentence(evening.slots)}</p>
      <Link to="/planning" className="button ghost bilan-session-link">
        Voir l'emploi du temps
      </Link>
    </section>
  )
}

/** "Aujourd'hui", "Demain", "Mer. 18 nov." or "Dans 2 semaines". */
function whenOf(due: DueView): string {
  if (due.day === null) return `Dans ${count(due.weeks ?? 1, 'semaine')}`
  const days = daysUntil(due.day)
  if (days <= 0) return "Aujourd'hui"
  if (days === 1) return 'Demain'
  const text = weekdayDate(due.day, true)
  return text.charAt(0).toUpperCase() + text.slice(1)
}
