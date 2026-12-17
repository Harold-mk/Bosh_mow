import { useState } from 'react'
import type { StudyDay } from '../../api.ts'
import { addDays, count, localDate } from '../../format.ts'

const WEEKS = 53 // columns, from a Sunday
const DAY_NAMES = ['', 'lun.', '', 'mer.', '', 'ven.', '']
// The intensity follows the minutes of the day, in the greens of the Accueil mockup.
const LEVELS = [
  { color: '#ebedf0', name: 'Aucune session' },
  { color: '#9be9a8', name: 'Moins de 15 minutes' },
  { color: '#40c463', name: '15 à 44 minutes' },
  { color: '#30a14e', name: '45 à 89 minutes' },
  { color: '#216e39', name: '90 minutes ou plus' },
]
const MONTH = new Intl.DateTimeFormat('fr-FR', { month: 'short' })
const DATE = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })

/** Régularité: a square per day over the last year, or over a past year, and the
 *  number of successful days in it (R26). */
export function Regularity({ days, today }: { days: StudyDay[]; today: string }) {
  const thisYear = localDate(today).getFullYear()
  const firstYear = days.length > 0 ? localDate(days[0].day).getFullYear() : thisYear
  const years = Array.from({ length: thisYear - firstYear + 1 }, (_, k) => thisYear - k)
  const [year, setYear] = useState(thisYear)

  const byDay = new Map(days.map((day) => [day.day, day]))
  const first = year === thisYear ? addDays(today, -364) : `${year}-01-01`
  const last = year === thisYear ? today : `${year}-12-31`
  const start = addDays(first, -localDate(first).getDay())
  const cells = []
  const months = []
  let successful = 0
  let previous = -1
  for (let week = 0; week < WEEKS; week += 1) {
    const sunday = addDays(start, 7 * week)
    const shown = localDate(sunday < first ? first : sunday)
    const month = shown.getMonth()
    // A month is named over its first week, unless it begins too late in the first one.
    const named = month !== previous && !(week === 0 && shown.getDate() > 7) && week < WEEKS - 1
    months.push(named ? MONTH.format(shown) : '')
    previous = month
    for (let weekday = 0; weekday < 7; weekday += 1) {
      const iso = addDays(sunday, weekday)
      if (iso < first || iso > last) {
        cells.push(<span key={iso} className="regularity-out" />)
        continue
      }
      const day = byDay.get(iso)
      const minutes = day ? day.review + day.notions + day.reading : 0
      if (day?.successful) successful += 1
      const color = LEVELS[level(minutes)].color
      const hover = tip(iso, minutes, day?.successful ?? false)
      cells.push(<span key={iso} title={hover} style={{ background: color }} />)
    }
  }
  const when = year === thisYear ? 'au cours de la dernière année' : `en ${year}`
  const title = titleOf(successful, when)

  return (
    <section className="card regularity" aria-label="Régularité">
      <div className="regularity-main">
        <h2>{title}</h2>
        <div className="regularity-frame">
          <div className="regularity-grid">
            <div className="regularity-months" aria-hidden="true">
              <span />
              {months.map((name, k) => (
                <span key={k}>{name}</span>
              ))}
            </div>
            <div className="regularity-body">
              <div className="regularity-days" aria-hidden="true">
                {DAY_NAMES.map((name, k) => (
                  <span key={k}>{name}</span>
                ))}
              </div>
              <div className="regularity-cells" role="img" aria-label={title}>
                {cells}
              </div>
            </div>
            <div className="regularity-legend">
              <span>Un jour est réussi dès que la session minimum est faite.</span>
              <span className="regularity-scale">
                Moins
                {LEVELS.map((step) => (
                  <span key={step.color} title={step.name} style={{ background: step.color }} />
                ))}
                Plus
              </span>
            </div>
          </div>
        </div>
      </div>
      {years.length > 1 && (
        <div className="regularity-years" role="tablist" aria-label="Année">
          {years.map((option) => (
            <button
              key={option}
              type="button"
              role="tab"
              aria-selected={option === year}
              onClick={() => setYear(option)}
            >
              {option}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

function level(minutes: number): number {
  if (minutes === 0) return 0
  if (minutes < 15) return 1
  if (minutes < 45) return 2
  return minutes < 90 ? 3 : 4
}

/** "40 minutes le 3 nov. 2026", and whether the minimum was missed. */
function tip(iso: string, minutes: number, successful: boolean): string {
  const when = DATE.format(localDate(iso))
  if (minutes === 0) return successful ? `Minimum fait le ${when}` : `Aucune session le ${when}`
  return `${count(minutes, 'minute')} le ${when}${successful ? '' : ' (minimum non atteint)'}`
}

function titleOf(successful: number, when: string): string {
  if (successful === 0) return `Aucun jour réussi ${when}`
  return `${count(successful, 'jour réussi', 'jours réussis')} ${when}`
}
