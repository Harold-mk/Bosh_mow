import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  type Evening,
  getPlanning,
  getStatistics,
  getStudyDays,
  getToday,
  listEvaluations,
  messageOf,
  type PlannedSlot,
  type Statistics,
  type StudyDay,
  type Today,
  type UpcomingEvaluation,
} from '../../api.ts'
import { DotBar } from '../../components/DotBar.tsx'
import { Icon } from '../../components/Icon.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { useSettings } from '../../components/Layout.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { evaluationTitle, nextEvaluation, purpose } from '../../evaluations.ts'
import {
  addDays,
  count,
  dayAndMonth,
  dayLabel,
  dayToCome,
  duration,
  isoDay,
  localDate,
  weekdayDate,
} from '../../format.ts'
import { clock, eveningStart, hour, slotLines, subjectsOf } from '../../planning.ts'
import './HomeScreen.css'
import { Regularity } from './Regularity.tsx'

const RECENT = 14 // days of study time
const TALLEST = 150 // minutes: a bar of 120 px; the 15 minutes of the minimum are 12 px
const INITIAL = new Intl.DateTimeFormat('fr-FR', { weekday: 'narrow' })

/** Accueil: the day, the button that starts the session, the programme of the evening
 *  and the next evaluation, then the regularity, the study time of the last 14 days
 *  and the mastery by subject. */
export function HomeScreen() {
  const { settings } = useSettings()
  const [day, setDay] = useState<Today>()
  const [evening, setEvening] = useState<Evening>()
  const [next, setNext] = useState<UpcomingEvaluation>()
  const [days, setDays] = useState<StudyDay[]>()
  const [stats, setStats] = useState<Statistics>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    getToday().then(setDay, (reason: unknown) => setError(messageOf(reason)))
    // Only cards: what cannot be read, Accueil does not show.
    listEvaluations().then((evaluations) => setNext(nextEvaluation(evaluations)), () => {})
    const today = isoDay(new Date())
    getPlanning(today, today).then(([tonight]) => setEvening(tonight), () => {})
    getStudyDays().then(setDays, () => {})
    getStatistics('four_weeks').then(setStats, () => {})
  }, [])

  const now = new Date()
  const today = isoDay(now)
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
          {evening && <Tonight slots={evening.slots} />}
          <KeyFigure label="Jours réussis" value={day.successful_days} context={dayContext(day)} />
        </div>
      )}
      {(evening || next) && (
        <div className="home-evening">
          {evening && <Programme slots={evening.slots} due={day?.due} />}
          {next && (
            <NextEvaluation evaluation={next} at={eveningStart(settings, next.day)} />
          )}
        </div>
      )}
      {days && <Regularity days={days} today={today} />}
      {(days || stats) && (
        <div className="home-charts">
          {days && <RecentTime days={days} today={today} />}
          {stats && <MasteryBySubject subjects={stats.subjects} />}
        </div>
      )}
    </>
  )
}

/** Temps d'étude: a bar of minutes per day over the last 14 days, the minimum of 15
 *  minutes marked; today's bar is gray while the day is not over. */
function RecentTime({ days, today }: { days: StudyDay[]; today: string }) {
  const byDay = new Map(days.map((day) => [day.day, day]))
  const bars = Array.from({ length: RECENT }, (_, k) => {
    const iso = addDays(today, k - RECENT + 1)
    const day = byDay.get(iso)
    const minutes = day ? day.review + day.notions + day.reading : 0
    return { iso, minutes, today: k === RECENT - 1 }
  })
  return (
    <section className="card home-time">
      <div className="home-section-head">
        <h2>Temps d'étude</h2>
        <span className="hint">minutes par jour, 14 derniers jours</span>
      </div>
      <div
        className="home-time-bars"
        role="img"
        aria-label="Minutes d'étude par jour sur 14 jours, avec la ligne du minimum de 15 minutes"
      >
        <span className="home-time-minimum" />
        {bars.map((bar) => (
          <span
            key={bar.iso}
            className={bar.minutes === 0 ? 'none' : bar.today ? 'today' : undefined}
            style={{ height: barHeight(bar.minutes) }}
            title={`${weekdayDate(bar.iso, true)} · ${bar.minutes ? duration(bar.minutes) : 'pas de session'}`}
          />
        ))}
      </div>
      <div className="home-time-days" aria-hidden="true">
        {bars.map((bar) => (
          <span key={bar.iso} className={bar.today ? 'today' : undefined}>
            {INITIAL.format(localDate(bar.iso)).toUpperCase()}
          </span>
        ))}
      </div>
      <span className="hint home-time-key">
        <span aria-hidden="true" />
        Minimum de 15 minutes
      </span>
    </section>
  )
}

function barHeight(minutes: number): number {
  return minutes > 0 ? Math.max(4, Math.round((Math.min(minutes, TALLEST) / TALLEST) * 120)) : 4
}

/** Maîtrise par matière (R29): a bar of 20 dots each, the threshold after the 16th. */
function MasteryBySubject({ subjects }: { subjects: Statistics['subjects'] }) {
  return (
    <section className="card home-mastery">
      <div className="home-section-head">
        <h2>Maîtrise par matière</h2>
        <span className="hint home-threshold">
          <span aria-hidden="true" />
          Seuil de maîtrise : 80 %
        </span>
      </div>
      {subjects.length === 0 && <p className="hint">Aucune matière pour l'instant.</p>}
      {subjects.map((subject) => (
        <div key={subject.id} className="home-mastery-line">
          <span className="home-mastery-name">
            <span>{subject.name}</span>
            {subject.mastery.reached && (
              <span aria-label="maîtrisée" role="img">
                <Icon name="check" size={14} />
              </span>
            )}
          </span>
          <DotBar percent={subject.mastery.percent} threshold />
          <span className={subject.mastery.percent >= 80 ? 'mono' : 'mono secondary'}>
            {subject.mastery.percent} %
          </span>
        </div>
      ))}
    </section>
  )
}

/** Ce soir: when the evening goes on, and with what (R36). */
function Tonight({ slots }: { slots: PlannedSlot[] }) {
  const next = slots.find((slot) => slot.kind !== 'pause' && slot.state === 'planned')
  return (
    <KeyFigure
      label="Ce soir"
      value={next ? clock(next.start) : '—'}
      context={next ? subjectsOf(slots) : 'Tout est fait pour ce soir.'}
    />
  )
}

/** Au programme ce soir: the evening of today, slot by slot, as the planning has it. */
function Programme({ slots, due }: { slots: PlannedSlot[]; due: number | undefined }) {
  const last = slots[slots.length - 1]
  return (
    <section className="card home-programme">
      <div className="home-section-head">
        <h2>Au programme ce soir</h2>
        <span className="mono home-programme-total">
          {duration(last.start + last.minutes - slots[0].start)}
        </span>
      </div>
      <ul>
        {slots.map((slot, k) => {
          const [title, line] = programmeLines(slot, due)
          return (
            <li key={k} className={slot.state === 'done' ? 'done' : undefined}>
              <span className="mono">{clock(slot.start)}</span>
              <span className="home-programme-what">
                <span className="home-programme-title">
                  {title}
                  {slot.state === 'done' && (
                    <span aria-label="fait" role="img">
                      <Icon name="check" size={14} />
                    </span>
                  )}
                </span>
                <span className="hint">{line}</span>
              </span>
              <span className="mono hint">{duration(slot.minutes)}</span>
            </li>
          )
        })}
      </ul>
      <Link to="/planning" className="button ghost home-programme-link">
        Voir l'emploi du temps
      </Link>
    </section>
  )
}

/** A slot of the programme: "Statistiques · chapitre 4" over the title of its notion,
 *  the daily queue over the questions to review. */
function programmeLines(slot: PlannedSlot, due: number | undefined): [string, string] {
  if (slot.kind === 'queue') {
    if (slot.state === 'done' || due === undefined) return ['File du jour', 'Questions à réviser']
    return ['File du jour', due ? `${count(due, 'question')} à réviser` : 'Rien à réviser']
  }
  if (slot.kind === 'notion') {
    return [
      `${slot.subject} · chapitre ${slot.chapter_number}`,
      slot.notion_title ?? `${slot.chapter_title}, pas encore découpé en notions`,
    ]
  }
  if (slot.kind === 'pause') return ['Pause', 'Compte à rebours fixe']
  return slotLines(slot)
}

/** The next evaluation: its day first, then how it is taken and what it is for. */
function NextEvaluation({ evaluation, at }: { evaluation: UpcomingEvaluation; at: number }) {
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
          : `${when.charAt(0).toUpperCase()}${when.slice(1)} à ${hour(at)}. ${taking}`}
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
