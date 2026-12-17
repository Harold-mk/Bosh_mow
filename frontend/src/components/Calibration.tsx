import type { CalibrationLine, Confidence } from '../api.ts'
import { DotBar } from './DotBar.tsx'
import './Calibration.css'

const CONFIDENCES: { confidence: Confidence; name: string; dots: number }[] = [
  { confidence: 'sure', name: 'Sûr', dots: 3 },
  { confidence: 'hesitant', name: 'Hésitant', dots: 2 },
  { confidence: 'guess', name: 'Au hasard', dots: 1 },
]

type Props = {
  lines: CalibrationLine[]
  sentence?: string // what they say, once there are enough answers
  counted?: boolean // "12 / 14" rather than a percent: a session has few answers
}

/** Calibrage de ta confiance: how often each confidence is right (R6). */
export function Calibration({ lines, sentence, counted = false }: Props) {
  const rate = (line: CalibrationLine) =>
    counted ? `${line.right} / ${line.given}` : `${line.percent} %`
  return (
    <section className={counted ? 'card calibration counted' : 'card calibration'}>
      <div className="calibration-head">
        <h2>Calibrage de ta confiance</h2>
        <span className="hint">réponses justes</span>
      </div>
      {CONFIDENCES.map(({ confidence, name, dots }) => {
        const line = lines.find((found) => found.confidence === confidence)
        return (
          <div key={confidence} className="calibration-line">
            <span className="calibration-name">
              <span className="calibration-gauge" aria-hidden="true">
                {[0, 1, 2].map((dot) => (
                  <span key={dot} className={dot < dots ? 'on' : undefined} />
                ))}
              </span>
              {name}
            </span>
            <DotBar percent={line?.percent ?? 0} />
            <span className="mono">{line ? rate(line) : '—'}</span>
          </div>
        )
      })}
      {sentence && <p>{sentence}</p>}
      <p className="hint">
        Bien calibré, tu as raison quand tu es sûr et tu hésites quand c'est fragile.
      </p>
    </section>
  )
}
