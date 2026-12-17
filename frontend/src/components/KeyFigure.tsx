import type { ReactNode } from 'react'

type Props = {
  label: string
  value: number | string
  unit?: string
  context?: string // one line under the number
  children?: ReactNode // between the number and its line, such as a bar of dots
}

/** A key figure (docs/regles-design.md): the number first, in JetBrains Mono 40 px.
 *  Two or three per screen at most. */
export function KeyFigure({ label, value, unit, context, children }: Props) {
  return (
    <div className="card key-figure">
      <span className="label">{label}</span>
      <span className="key-figure-value">
        <span className="key-figure-number">{value}</span>
        {unit && <span className="key-figure-unit">{unit}</span>}
      </span>
      {children}
      {context && <span className="hint">{context}</span>}
    </div>
  )
}
