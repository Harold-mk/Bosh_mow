import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import {
  listSubjects,
  messageOf,
  saveSettings,
  type Settings,
  type SubjectSummary,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { Segmented } from '../../components/Segmented.tsx'
import { Switch } from '../../components/Switch.tsx'
import { duration, shortDate } from '../../format.ts'

const WEEKDAY_MINUTES = [60, 90, 120]
const WEEKEND_MINUTES = [120, 180, 240]

type Props = {
  settings: Settings
  onSaved: (settings: Settings) => void
  onClose: () => void
}

/** Réglages du planning: the hour and the time of the evenings, saved as soon as they
 *  change, so that the grid follows at once (R36); the plan "si… alors…" and its
 *  reminder (R25); and the exam dates, which each subject page changes. */
export function PlanningSettings({ settings, onSaved, onClose }: Props) {
  const [planIf, setPlanIf] = useState(settings.plan_if)
  const [planThen, setPlanThen] = useState(settings.plan_then)
  const [subjects, setSubjects] = useState<SubjectSummary[]>()
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)
  const dialog = useRef<HTMLDivElement>(null)

  useEffect(() => {
    dialog.current?.focus()
    // Only a reminder of the dates: without them, the list stays empty.
    listSubjects().then(setSubjects, () => setSubjects([]))
  }, [])

  async function save(changes: Partial<Settings>) {
    setError(undefined)
    setSaving(true)
    try {
      onSaved(await saveSettings({ ...settings, ...changes }))
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setSaving(false)
    }
  }

  /** The plan is saved when a field is left, with both its parts. */
  function savePlan() {
    const [ifText, thenText] = [planIf.trim(), planThen.trim()]
    if (!ifText || !thenText) {
      setPlanIf(settings.plan_if)
      setPlanThen(settings.plan_then)
    } else if (ifText !== settings.plan_if || thenText !== settings.plan_then) {
      void save({ plan_if: ifText, plan_then: thenText })
    }
  }

  function close() {
    savePlan()
    onClose()
  }

  return (
    <div
      className="dialog-backdrop"
      onKeyDown={(event) => {
        if (event.key === 'Escape') close()
      }}
    >
      <div
        ref={dialog}
        tabIndex={-1}
        className="card dialog planning-settings"
        role="dialog"
        aria-modal="true"
        aria-labelledby="planning-settings-title"
      >
        <div className="planning-settings-head">
          <h2 id="planning-settings-title">Réglages du planning</h2>
          <button type="button" className="icon-button" aria-label="Fermer" onClick={close}>
            <Icon name="close" size={16} />
          </button>
        </div>
        <p className="hint">Les changements s'appliquent tout de suite à la grille.</p>
        {error && <Notice>{error}</Notice>}
        <EveningFields
          name="En semaine"
          id="planning-weekday"
          start={settings.weekday_start}
          minutes={settings.weekday_minutes}
          options={WEEKDAY_MINUTES}
          onStart={(start) => void save({ weekday_start: start })}
          onMinutes={(minutes) => void save({ weekday_minutes: minutes })}
        />
        <EveningFields
          name="Le week-end"
          id="planning-weekend"
          start={settings.weekend_start}
          minutes={settings.weekend_minutes}
          options={WEEKEND_MINUTES}
          onStart={(start) => void save({ weekend_start: start })}
          onMinutes={(minutes) => void save({ weekend_minutes: minutes })}
        />
        <div className="planning-settings-part">
          <h3>Plan « si… alors… »</h3>
          <div className="planning-plan">
            <label htmlFor="planning-if">Si</label>
            <input
              id="planning-if"
              className="field"
              value={planIf}
              onChange={(event) => setPlanIf(event.target.value)}
              onBlur={savePlan}
            />
            <label htmlFor="planning-then">alors</label>
            <input
              id="planning-then"
              className="field"
              value={planThen}
              onChange={(event) => setPlanThen(event.target.value)}
              onBlur={savePlan}
            />
          </div>
          <p className="hint">
            Un plan précis, lié à un moment de ta journée, double tes chances de t'y tenir.
          </p>
          <div className="planning-reminder">
            <span>
              <span className="planning-reminder-label">Rappel à l'heure du plan</span>
              <span className="hint">
                Une notification de Windows au début de ta soirée, sauf si la séance minimum
                est déjà faite. Un clic dessus ouvre Bosh mow.
              </span>
            </span>
            <Switch
              label="Rappel à l'heure du plan"
              on={settings.reminder}
              disabled={saving}
              onChange={(on) => void save({ reminder: on })}
            />
          </div>
        </div>
        <div className="planning-settings-part">
          <h3>Dates d'examen</h3>
          <p className="hint">Elles se règlent sur la page de chaque matière.</p>
          {subjects && subjects.length > 0 && (
            <ul className="planning-exams">
              {subjects.map((subject) => (
                <li key={subject.id}>
                  <Link to={`/matieres/${subject.id}`}>{subject.name}</Link>
                  <span className="mono">{shortDate(subject.exam_date)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="actions">
          <button type="button" className="button primary" onClick={close}>
            Terminé
          </button>
        </div>
      </div>
    </div>
  )
}

type EveningProps = {
  name: string
  id: string
  start: number
  minutes: number
  options: number[]
  onStart: (start: number) => void
  onMinutes: (minutes: number) => void
}

/** When the evenings start, and how long they last (R11). */
function EveningFields({ name, id, start, minutes, options, onStart, onMinutes }: EveningProps) {
  // The field keeps what is typed: an hour half typed is not one yet.
  const [time, setTime] = useState(asTime(start))
  // A time chosen at the first launch that the planning does not offer stays offered.
  const durations = options.includes(minutes) ? options : [...options, minutes].sort((a, b) => a - b)
  return (
    <div className="planning-settings-part">
      <h3>{name}</h3>
      <div className="planning-evening">
        <label htmlFor={id} className="label">
          Début
        </label>
        <input
          id={id}
          type="time"
          className="field mono planning-time"
          value={time}
          onChange={(event) => {
            setTime(event.target.value)
            const [hours, rest] = event.target.value.split(':').map(Number)
            if (event.target.value && hours * 60 + rest !== start) onStart(hours * 60 + rest)
          }}
        />
        <span className="label">Durée</span>
        <Segmented
          label={`Durée ${name.toLowerCase()}`}
          options={durations.map((m) => ({ value: m, label: duration(m) }))}
          value={minutes}
          onChange={onMinutes}
          small
          mono
        />
      </div>
    </div>
  )
}

/** Minutes after midnight as the value of a time field: "09:05". */
function asTime(minutes: number): string {
  const hours = String(Math.floor(minutes / 60)).padStart(2, '0')
  return `${hours}:${String(minutes % 60).padStart(2, '0')}`
}
