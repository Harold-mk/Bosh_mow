import { Fragment } from 'react'
import './DotBar.css'

const DOTS = 20 // one per 5 %
const THRESHOLD = 16 // 80 %: the mark comes after the 16th dot

/** A bar of 20 dots, one per 5 % rounded (docs/regles-design.md), with the threshold
 *  of mastery marked after the 16th; the exact percent is written beside it. */
export function DotBar({ percent, threshold = false }: { percent: number; threshold?: boolean }) {
  const filled = Math.round(percent / 5)
  return (
    <span className="dot-bar" aria-hidden="true">
      {Array.from({ length: DOTS }, (_, k) => (
        <Fragment key={k}>
          {threshold && k === THRESHOLD && <span className="dot-bar-threshold" />}
          <span className={k < filled ? 'dot on' : 'dot'} />
        </Fragment>
      ))}
    </span>
  )
}
