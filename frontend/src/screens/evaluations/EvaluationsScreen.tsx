import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  listEvaluations,
  listPastEvaluations,
  messageOf,
  type PastEvaluation,
  type UpcomingEvaluation,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { useSettings } from '../../components/Layout.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { Segmented } from '../../components/Segmented.tsx'
import {
  contentLabel,
  evaluationTitle,
  isOpen,
  kindLabel,
  nextEvaluation,
} from '../../evaluations.ts'
import { count, daysUntil, dayToCome, duration, weekdayDate } from '../../format.ts'
import { eveningStart, hour } from '../../planning.ts'
import './EvaluationsScreen.css'

type Tab = 'upcoming' | 'past'
type Lists = { upcoming: UpcomingEvaluation[]; past: PastEvaluation[] }

/** Mes évaluations: the next one and its button, then those to come or those handed
 *  in, and how they work (R19 to R24). */
export function EvaluationsScreen() {
  const [lists, setLists] = useState<Lists>()
  const [tab, setTab] = useState<Tab>('upcoming')
  const [error, setError] = useState<string>()

  useEffect(() => {
    Promise.all([listEvaluations(), listPastEvaluations()]).then(
      ([upcoming, past]) => setLists({ upcoming, past }),
      (reason: unknown) => setError(messageOf(reason)),
    )
  }, [])

  const next = lists && nextEvaluation(lists.upcoming)
  return (
    <>
      <PageHeader label="Évaluations" title="Mes évaluations" />
      {error && <Notice>{error}</Notice>}
      {lists && (
        <>
          {next && <NextCard evaluation={next} />}
          <Segmented
            label="Filtrer les évaluations"
            options={[
              { value: 'upcoming', label: 'À venir', count: lists.upcoming.length },
              { value: 'past', label: 'Passées', count: lists.past.length },
            ]}
            value={tab}
            onChange={setTab}
          />
          {tab === 'upcoming' ? (
            <UpcomingList evaluations={lists.upcoming} />
          ) : (
            <PastList evaluations={lists.past} />
          )}
          <HowItWorks />
        </>
      )}
    </>
  )
}

/** The next evaluation, and the button that starts it once it can be taken. */
function NextCard({ evaluation }: { evaluation: UpcomingEvaluation }) {
  const { settings } = useSettings()
  const open = isOpen(evaluation)
  const action = evaluation.started ? "Reprendre l'évaluation" : "Commencer l'évaluation"
  return (
    <section className="card next-evaluation">
      <div className="next-evaluation-text">
        <span className="label">
          Prochaine évaluation · {dayToCome(evaluation.day)} à{' '}
          {hour(eveningStart(settings, evaluation.day))}
        </span>
        <span className="next-evaluation-title">{evaluationTitle(evaluation)}</span>
        <span className="chips">
          <span className="chip">{kindLabel(evaluation)}</span>
          <span className="chip">{duration(evaluation.minutes)}</span>
          <span className="chip">{contentLabel(evaluation)}</span>
          <span className="chip">sans le cours</span>
        </span>
      </div>
      <div className="next-evaluation-action">
        {open ? (
          <Link to={`/evaluations/${evaluation.id}`} className="button primary">
            {action}
          </Link>
        ) : (
          <button type="button" className="button primary" disabled>
            {action}
          </button>
        )}
        <span className="hint">{nextHint(evaluation, open)}</span>
      </div>
    </section>
  )
}

function nextHint(evaluation: UpcomingEvaluation, open: boolean): string {
  if (evaluation.started) return 'Le temps court, même app fermée.'
  if (open) return 'Chronométrée : le temps court dès le début, même app fermée.'
  return daysUntil(evaluation.day) === 1
    ? 'Disponible demain.'
    : `Disponible le ${weekdayDate(evaluation.day)}.`
}

/** The evaluations to come, by their day; never late (R27). */
function UpcomingList({ evaluations }: { evaluations: UpcomingEvaluation[] }) {
  const { settings } = useSettings()
  if (evaluations.length === 0) {
    return (
      <p className="card evaluations-empty">
        Aucune évaluation prévue pour l'instant. Celle d'un chapitre vient deux jours après
        l'étude de sa dernière notion.
      </p>
    )
  }
  return (
    <section className="card evaluation-list">
      {evaluations.map((evaluation) => (
        <Row
          key={evaluation.id ?? keyOf(evaluation)}
          day={evaluation.day}
          at={eveningStart(settings, evaluation.day)}
          minutes={evaluation.minutes}
          title={evaluationTitle(evaluation)}
          kind={kindLabel(evaluation)}
          meta={contentLabel(evaluation)}
          status={upcomingStatus(evaluation)}
          current
          to={evaluation.id === null ? undefined : `/evaluations/${evaluation.id}`}
        />
      ))}
    </section>
  )
}

/** An evaluation not composed yet has no id: what it is, in its subject. */
function keyOf({ subject_id, kind, chapter_number, attempt }: UpcomingEvaluation): string {
  return `${subject_id}-${kind}-${chapter_number}-${attempt}`
}

function upcomingStatus(evaluation: UpcomingEvaluation): string {
  if (evaluation.started) return 'En cours'
  return isOpen(evaluation) ? 'Disponible' : 'Prévue'
}

/** The evaluations handed in, the latest first, with their mark once graded (R23). */
function PastList({ evaluations }: { evaluations: PastEvaluation[] }) {
  if (evaluations.length === 0) {
    return <p className="card evaluations-empty">Aucune évaluation passée pour l'instant.</p>
  }
  return (
    <section className="card evaluation-list">
      {evaluations.map((evaluation) => (
        <Row
          key={evaluation.id}
          day={evaluation.day}
          minutes={evaluation.minutes}
          title={evaluationTitle(evaluation)}
          kind={kindLabel(evaluation)}
          meta={pastMeta(evaluation)}
          score={evaluation.percent}
          status={pastStatus(evaluation)}
          passed={evaluation.passed === true}
          to={
            evaluation.percent === null
              ? `/evaluations/${evaluation.id}`
              : `/evaluations/${evaluation.id}/resultat`
          }
        />
      ))}
    </section>
  )
}

function pastMeta(evaluation: PastEvaluation): string {
  if (evaluation.percent === null) return 'Claude corrige ta copie.'
  const parts = [
    evaluation.previous_percent === null
      ? 'Corrigée'
      : `Après un premier essai à ${evaluation.previous_percent} %`,
  ]
  if (evaluation.points_added > 0) {
    const added = count(evaluation.points_added, 'point ajouté', 'points ajoutés')
    parts.push(`${added} après contestation`)
  }
  if (!evaluation.passed) parts.push('notions ratées reprises dans la file du jour')
  else if (evaluation.retake) {
    const done = evaluation.retake === 'done' ? 'fait' : 'prévu'
    parts.push(`rattrapage ${done} sur les objectifs pas encore acquis`)
  }
  return parts.join(', ')
}

function pastStatus(evaluation: PastEvaluation): string {
  if (evaluation.percent === null) return 'Correction en attente'
  if (evaluation.passed) return 'Validé'
  if (evaluation.retake === 'planned') return 'Rattrapage prévu'
  return evaluation.retake === 'done' ? 'Rattrapage fait' : 'Non validé'
}

type RowProps = {
  day: string
  at?: number // to come: the hour of its evening, which it opens (R36)
  minutes: number
  title: string
  kind: string
  meta: string
  status: string
  score?: number | null // a mark, in percent
  passed?: boolean // validated: its status checked and in bold
  current?: boolean // to come: its status in black
  to?: string // where it leads: its intro, its waiting or its result
}

/** One evaluation: its day and length, what it is, its mark and where it stands. */
function Row(props: RowProps) {
  const { day, at, minutes, title, kind, meta, status, score, passed, current, to } = props
  const state = passed ? ' passed' : current ? ' current' : ''
  const content = (
    <>
      <span className="evaluation-when">
        <span className="mono">{weekdayDate(day, true)}</span>
        <span className="hint">
          {at === undefined ? '' : `${hour(at)} · `}
          {duration(minutes)}
        </span>
      </span>
      <span className="evaluation-what">
        <span className="evaluation-heading">
          <span className="evaluation-title">{title}</span>
          <span className="chip">{kind}</span>
        </span>
        <span className="hint">{meta}</span>
      </span>
      <span className="evaluation-end">
        {score != null && <span className="mono">{score} %</span>}
        <span className={`evaluation-status${state}`}>
          {passed && <Icon name="check" size={14} />}
          {status}
        </span>
      </span>
    </>
  )
  return to ? (
    <Link to={to} className="evaluation-row link">
      {content}
    </Link>
  ) : (
    <div className="evaluation-row">{content}</div>
  )
}

/** The kinds of evaluation, and when each comes (R19, R20, R24). */
function HowItWorks() {
  return (
    <section className="card evaluations-how">
      <h2>Comment ça marche</h2>
      <div className="evaluations-how-grid">
        <span>
          <strong>Chapitre.</strong> Deux jours après l'étude de sa dernière notion. Il est
          validé à partir de 80 %.
        </span>
        <span>
          <strong>Rattrapage.</strong> Quelques jours après un échec, sur ce qui a été raté
          seulement.
        </span>
        <span>
          <strong>Mi-parcours.</strong> À mi-chemin entre le début de la matière et l'examen
          final, sur les chapitres étudiés.
        </span>
        <span>
          <strong>Examen final.</strong> Une semaine avant ta date, sur toute la matière,
          avec une épreuve pratique.
        </span>
        <span>
          <strong>Retest.</strong> 30 puis 90 jours après l'examen final, pour vérifier que
          tu as retenu.
        </span>
      </div>
    </section>
  )
}
