import type { Evening, PlannedSlot } from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { duration, localDate } from '../../format.ts'
import { clock, slotLines } from '../../planning.ts'
import type { Choice } from './PlanningScreen.tsx'

const PX = 1.1 // pixels per minute
const DAY_END = 24 * 60

type Props = {
  evenings: Evening[]
  today: string
  chosen: Choice | undefined
  onChoose: (choice: Choice | undefined) => void
}

/** The hour grid of the week: a column a day, each slot at its hour, as long as it
 *  lasts. The hours shown go at least from 9:00 to 21:00. */
export function WeekGrid({ evenings, today, chosen, onChoose }: Props) {
  const slots = evenings.flatMap((evening) => evening.slots)
  const first = Math.min(9 * 60, ...slots.map((slot) => slot.start))
  const last = Math.max(21 * 60, ...slots.map((slot) => slot.start + slot.minutes))
  const top = Math.floor(first / 60) * 60
  const bottom = Math.min(DAY_END, Math.ceil(last / 60) * 60)
  const hours: number[] = []
  for (let minutes = top; minutes <= bottom; minutes += 60) hours.push(minutes)
  const height = Math.round((bottom - top) * PX)
  const y = (minutes: number) => Math.round((minutes - top) * PX)

  return (
    <section aria-label="Grille de la semaine" className="card week-grid">
      <div className="week-grid-table">
        <span />
        {evenings.map((evening) => {
          const date = localDate(evening.day)
          const total = evening.slots
            .filter((slot) => slot.kind !== 'pause')
            .reduce((sum, slot) => sum + slot.minutes, 0)
          return (
            <div key={evening.day} className="week-grid-head">
              <span className="label">{weekday(date)}</span>
              <span className={evening.day === today ? 'week-grid-date today' : 'week-grid-date'}>
                {date.getDate()}
              </span>
              <span className="mono week-grid-total">{total ? duration(total) : '—'}</span>
            </div>
          )
        })}
        <div className="week-grid-hours" style={{ height }}>
          {hours.map((minutes) => (
            <span key={minutes} className="mono" style={{ top: y(minutes) }}>
              {clock(minutes)}
            </span>
          ))}
        </div>
        {evenings.map((evening) => (
          <div key={evening.day} className="week-grid-day" style={{ height }}>
            {hours.map((minutes) => (
              <span
                key={minutes}
                aria-hidden="true"
                className="week-grid-line"
                style={{ top: y(minutes) }}
              />
            ))}
            {evening.slots.map((slot, index) =>
              slot.kind === 'pause' ? (
                <span
                  key={index}
                  className="week-grid-pause"
                  title={`Pause, ${clock(slot.start)}, ${duration(slot.minutes)}`}
                  style={{ top: y(slot.start) + 1, height: blockHeight(slot) }}
                />
              ) : (
                <Block
                  key={index}
                  slot={slot}
                  top={y(slot.start) + 1}
                  selected={chosen?.day === evening.day && chosen.index === index}
                  onPick={(selected) =>
                    onChoose(selected ? undefined : { day: evening.day, index })
                  }
                />
              ),
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

type BlockProps = {
  slot: PlannedSlot
  top: number
  selected: boolean
  onPick: (selected: boolean) => void
}

/** A slot: its hour and its title, the line under it when there is room, and a check
 *  once done. */
function Block({ slot, top, selected, onPick }: BlockProps) {
  const [title, line] = slotLines(slot)
  const height = blockHeight(slot)
  const classes = ['week-grid-block', slot.kind, slot.state, selected && 'selected']
  const state = { done: ', fait', missed: ', pas fait', planned: '' }[slot.state]
  return (
    <button
      type="button"
      className={classes.filter(Boolean).join(' ')}
      style={{ top, height }}
      aria-label={`${title}, ${line}, ${clock(slot.start)}, ${duration(slot.minutes)}${state}`}
      aria-pressed={selected}
      onClick={() => onPick(selected)}
    >
      <span className="week-grid-block-title">
        <span className="mono">{clock(slot.start)}</span>
        <span className="week-grid-block-name">{title}</span>
        {slot.state === 'done' && <Icon name="check" size={12} />}
      </span>
      {height >= 30 && <span className="week-grid-block-line">{line}</span>}
    </button>
  )
}

function blockHeight(slot: PlannedSlot): number {
  return Math.max(5, Math.round(slot.minutes * PX) - 2)
}

/** "Lun.", "Mar."… */
function weekday(date: Date): string {
  const short = new Intl.DateTimeFormat('fr-FR', { weekday: 'short' }).format(date)
  return short.charAt(0).toUpperCase() + short.slice(1)
}
