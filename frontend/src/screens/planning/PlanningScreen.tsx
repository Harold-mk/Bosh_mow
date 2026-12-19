import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { type Evening, getPlanning, messageOf, type PlannedSlot } from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { useSettings } from '../../components/Layout.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { addDays, dayLabel, duration, isoDay, localDate } from '../../format.ts'
import { clock, hour, slotDetail } from '../../planning.ts'
import { PlanningSettings } from './PlanningSettings.tsx'
import { WeekGrid } from './WeekGrid.tsx'
import './PlanningScreen.css'

/** A slot chosen in the grid: its day and its place in the evening. */
export type Choice = { day: string; index: number }

/** Planning, after the Planning mockup: the timetable of the week, its slots counted
 *  back from the exam dates within the time of each day (R11, R36). */
export function PlanningScreen() {
  const { settings, onSettingsChange } = useSettings()
  const today = isoDay(new Date())
  const thisMonday = mondayOf(today)
  const [monday, setMonday] = useState(thisMonday)
  const [evenings, setEvenings] = useState<Evening[]>()
  const [chosen, setChosen] = useState<Choice>()
  // « Modifier dans le planning » of the Paramètres opens its settings at once.
  const asked = useLocation().state as { editing?: boolean } | null
  const [editing, setEditing] = useState(asked?.editing === true)
  const [error, setError] = useState<string>()

  // Read again for another week, and as soon as an hour or a duration changes.
  useEffect(() => {
    let current = true
    getPlanning(monday, addDays(monday, 6)).then(
      (found) => current && setEvenings(found),
      (reason: unknown) => current && setError(messageOf(reason)),
    )
    return () => {
      current = false
    }
  }, [monday, settings])

  function goTo(week: string) {
    setMonday(week)
    setChosen(undefined)
  }

  const slots = evenings?.flatMap((evening) => evening.slots) ?? []
  const counted = slots.filter((slot) => slot.kind !== 'pause')
  const planned = counted.reduce((sum, slot) => sum + slot.minutes, 0)
  const done = counted
    .filter((slot) => slot.state === 'done')
    .reduce((sum, slot) => sum + slot.minutes, 0)
  const selected = chosen && evenings?.find((e) => e.day === chosen.day)?.slots[chosen.index]

  return (
    <>
      <PageHeader
        label="Planning"
        title="Emploi du temps"
        action={
          <button type="button" className="button secondary" onClick={() => setEditing(true)}>
            <Icon name="sliders" size={16} />
            Réglages du planning
          </button>
        }
      />
      {error && <Notice>{error}</Notice>}
      <div className="planning-bar">
        <div className="planning-week">
          <button
            type="button"
            className="icon-button"
            aria-label="Semaine précédente"
            onClick={() => goTo(addDays(monday, -7))}
          >
            <Icon name="previous" />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Semaine suivante"
            onClick={() => goTo(addDays(monday, 7))}
          >
            <Icon name="next" />
          </button>
          <span className="planning-week-name">
            <span className="label">
              {monday === thisMonday
                ? 'Cette semaine'
                : monday < thisMonday
                  ? 'Semaine passée'
                  : 'Semaine à venir'}
            </span>
            <span className="planning-range">{weekRange(monday)}</span>
          </span>
          {monday !== thisMonday && (
            <button type="button" className="button ghost" onClick={() => goTo(thisMonday)}>
              Revenir à cette semaine
            </button>
          )}
        </div>
        <div className="planning-legend">
          <span>
            <span className="mono planning-total">{duration(planned)}</span> prévues ·{' '}
            {monday > thisMonday ? 'à venir' : `${duration(done)} faites`}
          </span>
          <span className="planning-key">
            <span className="planning-swatch queue" />
            File du jour
          </span>
          <span className="planning-key">
            <span className="planning-swatch notion" />
            Notion
          </span>
          <span className="planning-key">
            <span className="planning-swatch evaluation" />
            Évaluation
          </span>
        </div>
      </div>
      <div className="planning-body">
        {evenings && (
          <WeekGrid evenings={evenings} today={today} chosen={chosen} onChoose={setChosen} />
        )}
        <aside className="planning-side">
          <section className="card planning-detail">
            {selected && chosen ? (
              <Detail
                slot={selected}
                day={chosen.day}
                today={today}
                queueDone={queueDoneOn(evenings, today)}
                onClose={() => setChosen(undefined)}
              />
            ) : (
              <>
                <h2>Un créneau</h2>
                <p className="secondary">
                  Clique sur un créneau de la grille pour voir ce qui est prévu.
                </p>
              </>
            )}
          </section>
          <section className="card planning-note">
            <h2>Ton plan</h2>
            <p>
              Si {settings.plan_if}, alors {settings.plan_then}.
            </p>
            <p className="hint">
              Ta soirée commence à {hour(settings.weekday_start)} en semaine et à{' '}
              {hour(settings.weekend_start)} le week-end.{' '}
              {settings.reminder
                ? "Bosh mow te le rappelle à l'heure prévue, sauf si la séance minimum est déjà faite."
                : 'Le rappel se règle dans les réglages du planning.'}
            </p>
          </section>
          <section className="card planning-note">
            <h2>Comment c'est calculé</h2>
            <p>
              À rebours depuis tes dates d'examen, dans ton temps disponible :{' '}
              <span className="mono">
                {duration(settings.weekday_minutes * 5 + settings.weekend_minutes * 2)}
              </span>{' '}
              par semaine. Chaque soirée commence par l'évaluation du jour s'il y en a une,
              puis la file du jour, puis des notions de 30 minutes, avec une pause fixe de 5
              minutes entre deux. Chaque notion va à la matière la plus en retard sur son
              examen final.
            </p>
          </section>
        </aside>
      </div>
      {editing && (
        <PlanningSettings
          settings={settings}
          onSaved={onSettingsChange}
          onClose={() => setEditing(false)}
        />
      )}
    </>
  )
}

type DetailProps = {
  slot: PlannedSlot
  day: string
  today: string
  queueDone: boolean
  onClose: () => void
}

/** The detail of a slot: what it holds, when, and today, the way to start it. */
function Detail({ slot, day, today, queueDone, onClose }: DetailProps) {
  const { kind, title, what } = slotDetail(slot)
  const end = slot.start + slot.minutes
  return (
    <>
      <div className="planning-detail-head">
        <span className="label">{kind}</span>
        <button type="button" className="icon-button" aria-label="Fermer" onClick={onClose}>
          <Icon name="close" size={16} />
        </button>
      </div>
      <h2>{title}</h2>
      <span>
        {dayLabel(localDate(day))}, {clock(slot.start)} – {clock(end)} ·{' '}
        <span className="mono">{duration(slot.minutes)}</span>
      </span>
      <p className="secondary">{what}</p>
      {slot.state === 'done' && (
        <span className="planning-done">
          <Icon name="check" size={16} />
          Fait
        </span>
      )}
      {slot.state === 'missed' && (
        <p className="hint">
          Pas faite. Ses questions reviennent les jours suivants, sans aucun retard compté.
        </p>
      )}
      {slot.state === 'planned' && day === today && <Start slot={slot} queueDone={queueDone} />}
      {slot.state === 'planned' && day > today && (
        <p className="hint">
          Le contenu exact peut changer d'ici là : il est recalculé selon ce que tu étudies et
          tes résultats.
        </p>
      )}
    </>
  )
}

/** The slot of today starts the session: the daily queue first, then the notions. */
function Start({ slot, queueDone }: { slot: PlannedSlot; queueDone: boolean }) {
  if (slot.kind === 'evaluation') {
    return (
      <Link to="/evaluations" className="button primary planning-start">
        Voir l'évaluation
      </Link>
    )
  }
  return (
    <Link
      to={slot.kind === 'notion' && queueDone ? '/notion' : '/session'}
      className="button primary planning-start"
    >
      Lancer la séance
    </Link>
  )
}

function queueDoneOn(evenings: Evening[] | undefined, day: string): boolean {
  const evening = evenings?.find((e) => e.day === day)
  return Boolean(evening?.slots.some((s) => s.kind === 'queue' && s.state === 'done'))
}

/** The Monday of the week of a day. */
function mondayOf(day: string): string {
  return addDays(day, -((localDate(day).getDay() + 6) % 7))
}

/** "Du 16 au 22 novembre", "Du 30 novembre au 6 décembre", with the year if it is not
 *  this one. */
function weekRange(monday: string): string {
  const first = localDate(monday)
  const last = localDate(addDays(monday, 6))
  const month = (date: Date) => new Intl.DateTimeFormat('fr-FR', { month: 'long' }).format(date)
  const year = last.getFullYear() === new Date().getFullYear() ? '' : ` ${last.getFullYear()}`
  const sameMonth = first.getMonth() === last.getMonth()
  const from = sameMonth ? `${first.getDate()}` : `${first.getDate()} ${month(first)}`
  return `Du ${from} au ${last.getDate()} ${month(last)}${year}`
}
