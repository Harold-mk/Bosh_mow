import { useEffect, useState } from 'react'
import {
  type CalibrationLine,
  type Confidence,
  getStatistics,
  getStudyDays,
  type MasteryView,
  messageOf,
  type Period,
  type Statistics,
  type StudyDay,
} from '../../api.ts'
import { DotBar } from '../../components/DotBar.tsx'
import { Icon } from '../../components/Icon.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { Segmented } from '../../components/Segmented.tsx'
import { count, duration, isoDay } from '../../format.ts'
import { StudyTimeChart } from './StudyTimeChart.tsx'
import './StatsScreen.css'

const PERIODS: { value: Period; label: string }[] = [
  { value: 'four_weeks', label: '4 semaines' },
  { value: 'all', label: 'Depuis le début' },
]
const CONFIDENCES: { confidence: Confidence; name: string; dots: number }[] = [
  { confidence: 'sure', name: 'Sûr', dots: 3 },
  { confidence: 'hesitant', name: 'Hésitant', dots: 2 },
  { confidence: 'guess', name: 'Au hasard', dots: 1 },
]

/** Statistiques, after the Stats mockup: where the student stands, measured by the
 *  answers and the sessions, never by a feeling (S9, R28). */
export function StatsScreen() {
  const [period, setPeriod] = useState<Period>('four_weeks')
  const [stats, setStats] = useState<Statistics>()
  const [days, setDays] = useState<StudyDay[]>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    getStudyDays().then(setDays, (reason: unknown) => setError(messageOf(reason)))
  }, [])

  useEffect(() => {
    getStatistics(period).then(setStats, (reason: unknown) => setError(messageOf(reason)))
  }, [period])

  return (
    <>
      <PageHeader
        label="Statistiques"
        title="Où tu en es"
        action={
          <Segmented label="Période" options={PERIODS} value={period} onChange={setPeriod} />
        }
      />
      {error && <Notice>{error}</Notice>}
      {stats && <Figures stats={stats} />}
      {days && <StudyTimeChart days={days} today={isoDay(new Date())} />}
      {stats && (
        <>
          <div className="stats-parts">
            <BySubject stats={stats} />
            <Calibration lines={stats.calibration} sentence={stats.calibration_sentence} />
          </div>
          <Distractions stats={stats} />
        </>
      )}
    </>
  )
}

function Figures({ stats }: { stats: Statistics }) {
  const { minutes, days, answers } = stats
  const hours = minutes >= 60
  return (
    <div className="key-figures stats-figures">
      <KeyFigure
        label="Temps de travail"
        value={hours ? String(Math.round(minutes / 6) / 10).replace('.', ',') : minutes}
        unit={hours ? 'h' : 'min'}
        context={`sur ${count(days, 'jour')}, soit ${Math.round(minutes / days)} min par jour`}
      />
      <KeyFigure
        label="Jours réussis"
        value={stats.successful_days}
        unit={`/ ${days}`}
        context="Minimum du jour atteint"
      />
      <KeyFigure
        label="Réponses justes"
        value={answers.given ? answers.percent : '—'}
        unit={answers.given ? '%' : undefined}
        context={
          answers.given
            ? `${number(answers.right)} sur ${number(answers.given)}`
            : 'Aucune réponse sur la période'
        }
      />
      <KeyFigure
        label="Questions"
        value={number(answers.given)}
        context="répondues sur la période"
      />
    </div>
  )
}

/** Par matière: the mastery of each subject (R29), then its answers and its time over
 *  the period. */
function BySubject({ stats }: { stats: Statistics }) {
  return (
    <section className="card stats-subjects">
      <div className="stats-section-head">
        <h2>Par matière</h2>
        <span className="hint stats-threshold">
          <span aria-hidden="true" />
          Seuil : 80 %
        </span>
      </div>
      {stats.subjects.length === 0 ? (
        <p className="hint">Aucune matière pour l'instant.</p>
      ) : (
        <table className="stats-table">
          <colgroup>
            <col />
            <col />
            <col className="stats-percent" />
            <col className="stats-rate" />
            <col className="stats-time" />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Matière</th>
              <th scope="col" colSpan={2}>
                Maîtrise
              </th>
              <th scope="col">Justes</th>
              <th scope="col">Temps</th>
            </tr>
          </thead>
          <tbody>
            {stats.subjects.map((subject) => {
              const { mastery } = subject
              return (
                <tr key={subject.id}>
                  <th scope="row">
                    <span className="stats-subject-name">
                      {subject.name}
                      {mastery.reached && (
                        <span aria-label="maîtrisée" role="img">
                          <Icon name="check" size={14} />
                        </span>
                      )}
                    </span>
                    <span className="hint">{masteredLine(mastery)}</span>
                  </th>
                  <td className="stats-bar">
                    <DotBar percent={mastery.percent} threshold />
                  </td>
                  <td className={mastery.percent >= 80 ? 'mono' : 'mono secondary'}>
                    {mastery.percent} %
                  </td>
                  <td className="mono">
                    {subject.answers.given ? `${subject.answers.percent} %` : '—'}
                  </td>
                  <td className="mono secondary">{duration(subject.minutes)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </section>
  )
}

/** "3 notions maîtrisées sur 9, 2 chapitres découpés sur 6". */
export function masteredLine(mastery: MasteryView): string {
  const mastered = count(mastery.mastered, 'notion maîtrisée', 'notions maîtrisées')
  const notions = `${mastered} sur ${mastery.notions}`
  if (mastery.chapters_cut === mastery.chapters) return notions
  const cut = count(mastery.chapters_cut, 'chapitre découpé', 'chapitres découpés')
  return `${notions}, ${cut} sur ${mastery.chapters}`
}

/** Calibrage de ta confiance: how often each confidence is right (R6). */
export function Calibration({ lines, sentence }: { lines: CalibrationLine[]; sentence?: string }) {
  return (
    <section className="card stats-calibration">
      <div className="stats-section-head">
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
            <span className="mono">{line ? `${line.percent} %` : '—'}</span>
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

function Distractions({ stats }: { stats: Statistics }) {
  return (
    <section className="card stats-distractions">
      <div className="stats-distractions-title">
        <h2>Distractions</h2>
        <span className="hint">Ce que tu as signalé pendant tes sessions.</span>
      </div>
      <div className="stats-distractions-figures">
        <span>
          <span className="mono">{stats.wanderings}</span>
          <span className="hint">
            {stats.wanderings < 2 ? 'décrochage signalé' : 'décrochages signalés'}
          </span>
        </span>
        <span>
          <span className="mono">{stats.thoughts}</span>
          <span className="hint">
            {stats.thoughts < 2 ? 'pensée mise au parking' : 'pensées mises au parking'}
          </span>
        </span>
        <span>
          <span className="mono">
            {stats.fragile_hour === null ? '—' : `vers ${stats.fragile_hour} h`}
          </span>
          <span className="hint">
            {stats.fragile_hour === null
              ? 'moment le plus fragile, dès 3 décrochages'
              : 'moment le plus fragile'}
          </span>
        </span>
      </div>
    </section>
  )
}

/** A number with the French separator of thousands: "1 470". */
function number(n: number): string {
  return n.toLocaleString('fr-FR')
}
