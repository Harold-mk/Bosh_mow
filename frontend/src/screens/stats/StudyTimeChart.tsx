import { type CSSProperties, useState } from 'react'
import type { StudyDay } from '../../api.ts'
import { Segmented } from '../../components/Segmented.tsx'
import { addDays, dayAndMonth, duration, localDate, weekdayDate } from '../../format.ts'

type Mode = 'days' | 'weeks' | 'months'

/** A column of the chart: a day, or a week in the view by month. */
type Column = {
  review: number // minutes
  notions: number
  reading: number // free reading (R37)
  title: string // in the tooltip
  label: string // under the column, often empty
  today: boolean
}

/** How a view draws its columns, after the Stats mockup: each cell holds some minutes,
 *  the review at the bottom in black, the new notions above it in light gray, free
 *  reading on top in a darker gray. */
type Shape = {
  name: string
  cell: number // px, a square
  block: number // px between two columns
  wide: number // cells side by side in a column
  rows: number // at least: more when a column needs them
  unit: number // minutes in a cell
  step: number // rows between two hours written on the axis
  total: string
}

const GAP = 2 // px between two cells
const MINIMUM = 15 // minutes: the minimum session of the day (R12)
const SHAPES: Record<Mode, Shape> = {
  days: {
    name: 'Jours',
    ...{ cell: 8, block: 10, wide: 2, rows: 20, unit: 5, step: 6 },
    total: 'Total sur 28 jours',
  },
  weeks: {
    name: 'Semaines',
    ...{ cell: 8, block: 2, wide: 1, rows: 24, unit: 10, step: 6 },
    total: 'Total sur 12 semaines',
  },
  months: {
    name: 'Mois',
    ...{ cell: 6, block: 3, wide: 2, rows: 24, unit: 15, step: 4 },
    total: 'Total sur 12 mois',
  },
}
const MODES: Mode[] = ['days', 'weeks', 'months']

/** Temps d'étude: the minutes of review, of new notions and of free reading, by day
 *  over 4 or 12 weeks, or by week over 12 months. Hovering a column tells its minutes;
 *  the figures can also be shown in a table, as the grays are close. */
export function StudyTimeChart({ days, today }: { days: StudyDay[]; today: string }) {
  const [mode, setMode] = useState<Mode>('days')
  const [hovered, setHovered] = useState<number>()
  const [table, setTable] = useState(false)
  const shape = SHAPES[mode]
  const columns = columnsOf(mode, days, today)
  const pitch = shape.cell + GAP
  const cells = (minutes: number) =>
    minutes > 0 ? Math.max(1, Math.round(minutes / shape.unit)) : 0
  const filled = columns.map((column) => cells(total(column)))
  const rows = Math.max(shape.rows, Math.ceil(Math.max(0, ...filled) / shape.wide))
  const height = rows * pitch - GAP
  const columnWidth = shape.wide * pitch - GAP
  const width = columns.length * (columnWidth + shape.block) - shape.block
  const xOf = (j: number) => j * (columnWidth + shape.block)
  const busiest = filled.indexOf(Math.max(...filled))
  const shown = hovered ?? (filled[busiest] > 0 ? busiest : undefined)
  const sum = columns.reduce((minutes, column) => minutes + total(column), 0)
  const rowMinutes = shape.unit * shape.wide
  const per = mode === 'months' ? 'semaine' : 'jour'
  const description =
    `Temps d'étude par ${per}, révision, nouvelles notions et lecture empilées : ` +
    `${duration(sum)} en tout`
  const hours = []
  for (let row = 0; row <= rows; row += shape.step) hours.push(row)

  return (
    <section className="card study-chart" aria-label="Temps d'étude">
      <div className="study-chart-head">
        <h2 className="section-label">Temps d'étude</h2>
        <Segmented
          label="Granularité"
          small
          options={MODES.map((value) => ({ value, label: SHAPES[value].name }))}
          value={mode}
          onChange={(value) => {
            setMode(value)
            setHovered(undefined)
          }}
        />
      </div>
      <div className="study-chart-summary">
        <span className="study-chart-total">
          <span className="hint">{shape.total} :</span>
          <span className="mono">{duration(sum)}</span>
        </span>
        <span className="chart-legend">
          <span>
            <span className="chart-key review" />
            Révision
          </span>
          <span>
            <span className="chart-key notions" />
            Nouvelles notions
          </span>
          <span>
            <span className="chart-key reading" />
            Lecture
          </span>
        </span>
      </div>
      <div className="study-chart-frame">
        <div className="study-chart-axis mono" style={{ height }} aria-hidden="true">
          {hours.map((row) => (
            <span key={row} style={{ bottom: Math.min(row * pitch, height) }}>
              {row === 0 ? '0' : duration(row * rowMinutes)}
            </span>
          ))}
        </div>
        <div className="study-chart-plot">
          <div className="study-chart-area" onMouseLeave={() => setHovered(undefined)}>
            <svg
              width={width}
              height={height}
              role="img"
              aria-label={description}
            >
              {columns.map((column, j) => {
                const review = column.review > 0 ? Math.min(filled[j], cells(column.review)) : 0
                const notions =
                  column.notions > 0
                    ? Math.min(filled[j], review + cells(column.notions))
                    : review
                return Array.from({ length: rows * shape.wide }, (_, k) => {
                  const kind =
                    k < review ? 'review' : k < notions ? 'notions' : k < filled[j] ? 'reading' : 'empty'
                  return (
                    <rect
                      key={`${j}-${k}`}
                      className={kind}
                      x={xOf(j) + (k % shape.wide) * pitch}
                      y={height - Math.floor(k / shape.wide) * pitch - shape.cell}
                      width={shape.cell}
                      height={shape.cell}
                      rx={mode === 'months' ? 1 : 1.5}
                    />
                  )
                })
              })}
              {mode === 'days' && (
                <line
                  className="study-chart-minimum"
                  x1={0}
                  x2={width}
                  y1={height - (MINIMUM / rowMinutes) * pitch}
                  y2={height - (MINIMUM / rowMinutes) * pitch}
                />
              )}
              {shown !== undefined && (
                <>
                  <line
                    className="study-chart-cross"
                    x1={xOf(shown) + columnWidth / 2}
                    x2={xOf(shown) + columnWidth / 2}
                    y1={0}
                    y2={height}
                  />
                  <circle
                    className="study-chart-point"
                    cx={xOf(shown) + columnWidth / 2}
                    cy={height - (Math.max(Math.ceil(filled[shown] / shape.wide), 1) * pitch - GAP)}
                    r={4.5}
                  />
                </>
              )}
              {columns.map((_, j) => (
                <rect
                  key={`hit-${j}`}
                  className="study-chart-hit"
                  x={xOf(j) - shape.block / 2}
                  y={0}
                  width={columnWidth + shape.block}
                  height={height}
                  onMouseEnter={() => setHovered(j)}
                  onClick={() => setHovered(j)}
                />
              ))}
            </svg>
            {shown !== undefined && (
              <Tooltip
                column={columns[shown]}
                style={
                  shown > columns.length * 0.62
                    ? { right: width - xOf(shown) - columnWidth / 2 + 14 }
                    : { left: xOf(shown) + columnWidth / 2 + 14 }
                }
              />
            )}
          </div>
          <div className="study-chart-labels mono" aria-hidden="true">
            {columns.map((column, j) => (
              <span
                key={j}
                className={column.today ? 'today' : undefined}
                style={{ width: columnWidth + (j < columns.length - 1 ? shape.block : 0) }}
              >
                <span>{column.label}</span>
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="study-chart-foot">
        {mode === 'days' ? (
          <span className="hint study-chart-minimum-key">
            <span aria-hidden="true" />
            Minimum de 15 minutes par jour
          </span>
        ) : (
          <span />
        )}
        <button
          type="button"
          className="button ghost"
          aria-expanded={table}
          onClick={() => setTable(!table)}
        >
          {table ? 'Masquer les chiffres' : 'Voir les chiffres'}
        </button>
      </div>
      {table && <Figures columns={columns} byWeek={mode === 'months'} />}
    </section>
  )
}

function Tooltip({ column, style }: { column: Column; style: CSSProperties }) {
  return (
    <div className="study-chart-tooltip" role="status" style={style}>
      <div className="study-chart-tooltip-title">{column.title}</div>
      <div>
        <span>
          <span className="chart-key review" />
          Révision
        </span>
        <span className="mono">{duration(column.review)}</span>
      </div>
      <div>
        <span>
          <span className="chart-key notions" />
          Nouvelles notions
        </span>
        <span className="mono">{duration(column.notions)}</span>
      </div>
      <div>
        <span>
          <span className="chart-key reading" />
          Lecture
        </span>
        <span className="mono">{duration(column.reading)}</span>
      </div>
    </div>
  )
}

/** The figures of the chart, for the days or weeks with study time. */
function Figures({ columns, byWeek }: { columns: Column[]; byWeek: boolean }) {
  const studied = columns.filter((column) => total(column) > 0)
  if (studied.length === 0) return <p className="hint">Aucun temps d'étude sur cette période.</p>
  return (
    <table className="study-chart-table">
      <thead>
        <tr>
          <th scope="col">{byWeek ? 'Semaine' : 'Jour'}</th>
          <th scope="col">Révision</th>
          <th scope="col">Nouvelles notions</th>
          <th scope="col">Lecture</th>
          <th scope="col">Total</th>
        </tr>
      </thead>
      <tbody>
        {studied.map((column) => (
          <tr key={column.title}>
            <th scope="row">{column.title}</th>
            <td className="mono">{duration(column.review)}</td>
            <td className="mono">{duration(column.notions)}</td>
            <td className="mono">{duration(column.reading)}</td>
            <td className="mono">{duration(total(column))}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The columns of a view: the last 28 days, the days of the last 12 weeks from a
 *  Monday, or the last 52 weeks. */
function columnsOf(mode: Mode, days: StudyDay[], today: string): Column[] {
  const byDay = new Map(days.map((day) => [day.day, day]))
  const minutes = (iso: string) => {
    const day = byDay.get(iso)
    return { review: day?.review ?? 0, notions: day?.notions ?? 0, reading: day?.reading ?? 0 }
  }
  const fromMonday = (localDate(today).getDay() + 6) % 7
  const monday = addDays(today, -fromMonday)
  if (mode === 'days') {
    return Array.from({ length: 28 }, (_, k) => {
      const iso = addDays(today, k - 27)
      const date = localDate(iso)
      const last = k === 27
      return {
        ...minutes(iso),
        title: weekdayDate(iso, true),
        label: date.getDay() === 1 || last ? String(date.getDate()) : '',
        today: last,
      }
    })
  }
  if (mode === 'weeks') {
    const first = addDays(monday, -77)
    return Array.from({ length: 78 + fromMonday }, (_, k) => {
      const iso = addDays(first, k)
      return {
        ...minutes(iso),
        title: weekdayDate(iso, true),
        label: k % 14 === 0 ? dayAndMonth(iso).join(' ') : '',
        today: iso === today,
      }
    })
  }
  let previous = ''
  return Array.from({ length: 52 }, (_, k) => {
    const start = addDays(monday, -7 * (51 - k))
    let review = 0
    let notions = 0
    let reading = 0
    for (let day = 0; day < 7; day += 1) {
      const of = minutes(addDays(start, day))
      review += of.review
      notions += of.notions
      reading += of.reading
    }
    const [dayNumber, month] = dayAndMonth(start)
    const label = k > 0 && month !== previous ? month : ''
    previous = month
    const title = `Semaine du ${dayNumber} ${month}`
    return { review, notions, reading, title, label, today: k === 51 }
  })
}

function total(column: Column): number {
  return column.review + column.notions + column.reading
}
