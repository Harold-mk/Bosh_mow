import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import {
  type ChapterSummary,
  changeExamDate,
  getDescriptions,
  getSubject,
  getSubjectFigures,
  listChapters,
  messageOf,
  type DescriptionCount,
  type Resource,
  type Subject,
  type SubjectFigures,
} from '../../api.ts'
import { Calibration } from '../../components/Calibration.tsx'
import { DotBar } from '../../components/DotBar.tsx'
import { Icon } from '../../components/Icon.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import {
  count,
  daysUntil,
  fileSummary,
  longDate,
  masteredLine,
  timeFigure,
} from '../../format.ts'
import { PendingSplit } from './PendingSplit.tsx'
import './SubjectScreen.css'

const PARENTS = [{ label: 'Mes matières', to: '/matieres' }]

/** Matière: the page of one subject, its key figures measured by the answers (S9),
 *  its chapters, objectives and documents. */
export function SubjectScreen() {
  const subjectId = Number(useParams().subjectId)
  const [subject, setSubject] = useState<Subject>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    getSubject(subjectId).then(setSubject, (reason: unknown) => setError(messageOf(reason)))
  }, [subjectId])

  // The pages mostly in images are described once the chapters are validated (T11).
  const [descriptions, setDescriptions] = useState<DescriptionCount[]>([])
  const split = (subject?.chapters.length ?? 0) > 0
  useEffect(() => {
    if (!split) return
    // Only a progress line: if it cannot be read, the page shows no line.
    getDescriptions(subjectId).then(setDescriptions, () => {})
  }, [subjectId, split])

  // Where the notions of each chapter stand: proposed, validated, studied.
  const [summaries, setSummaries] = useState<ChapterSummary[]>([])
  useEffect(() => {
    if (!split) return
    // Only progress lines: if they cannot be read, the rows show none.
    listChapters(subjectId).then(setSummaries, () => {})
  }, [subjectId, split])

  // Its figures once it is cut: until then, nothing has been studied.
  const [figures, setFigures] = useState<SubjectFigures>()
  useEffect(() => {
    if (!split) return
    // Only figures: if they cannot be read, the page shows the exam alone.
    getSubjectFigures(subjectId).then(setFigures, () => {})
  }, [subjectId, split])

  if (error) {
    return (
      <>
        <PageHeader parents={PARENTS} title="Matière" />
        <Notice>{error}</Notice>
      </>
    )
  }
  if (!subject) return null

  return (
    <>
      <PageHeader
        parents={PARENTS}
        title={subject.name}
        action={
          lastRead(subject) && (
            <Link to={`/lecteur/${lastRead(subject)?.id}`} className="button secondary">
              <Icon name="course" size={16} />
              Lire le cours
            </Link>
          )
        }
      />
      <div className={figures ? 'key-figures fill' : 'key-figures'}>
        {figures && (
          <KeyFigure
            label="Maîtrise"
            value={figures.mastery.percent}
            unit="%"
            context={masteredLine(figures.mastery)}
          >
            <DotBar percent={figures.mastery.percent} threshold />
          </KeyFigure>
        )}
        <ExamTile subject={subject} onChanged={setSubject} />
        {figures && <FigureTiles figures={figures} />}
      </div>
      <div className="subject-columns">
        <section className="card subject-chapters">
          <h2>Chapitres</h2>
          {subject.chapters.length > 0 ? (
            <ol className="subject-list">
              {subject.chapters.map((chapter, k) => (
                <li key={k} className="subject-link">
                  <Link to={`/matieres/${subject.id}/chapitres/${k + 1}`} className="subject-row">
                    <span className="mono subject-number">{k + 1}</span>
                    <span className="subject-item">
                      <span className="subject-item-title">{chapter.title}</span>
                      <span className="hint">
                        {[chapter.role === 'core' ? 'Cœur' : 'Secondaire', notionsText(summaries[k])]
                          .filter(Boolean)
                          .join(' · ')}
                      </span>
                    </span>
                  </Link>
                </li>
              ))}
            </ol>
          ) : (
            <PendingSplit
              subjectId={subject.id}
              files={subject.resources}
              onValidated={setSubject}
            />
          )}
        </section>
        <div className="subject-side">
          <section className="card subject-section">
            <h2>Objectifs</h2>
            <ol className="subject-list">
              {subject.objectives.map((objective, k) => (
                <li key={k}>
                  <span className="mono subject-number">{k + 1}</span>
                  <span className="subject-objective">{objective}</span>
                </li>
              ))}
            </ol>
          </section>
          {figures && <Calibration lines={figures.calibration} />}
          <section className="card subject-section">
            <h2>Documents</h2>
            <ul className="subject-files">
              {subject.resources.map((resource) => (
                <li key={resource.id} className="subject-link">
                  <Link to={`/lecteur/${resource.id}`} className="subject-file">
                  <Icon name="file" />
                  <span className="subject-item">
                    <span className="subject-item-title">{resource.file_name}</span>
                    <span className="hint">{fileSummary(resource)}</span>
                    {descriptions
                      .filter((progress) => progress.resource_id === resource.id)
                      .map((progress) => (
                        <span key={progress.resource_id} className="hint">
                          {describedText(progress)}
                        </span>
                      ))}
                  </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </>
  )
}

type ExamProps = { subject: Subject; onChanged: (subject: Subject) => void }

/** Examen final: the days left to the exam date, which can be moved; the final exam
 *  and the mid-term follow it as long as they are not started (R20). */
function ExamTile({ subject, onChanged }: ExamProps) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(subject.exam_date)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()
  const days = daysUntil(subject.exam_date)
  const examDate = `Le ${longDate(subject.exam_date)}`

  async function save() {
    setSaving(true)
    setError(undefined)
    try {
      onChanged(await changeExamDate(subject.id, value))
      setEditing(false)
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setSaving(false)
    }
  }

  function cancel() {
    setEditing(false)
    setValue(subject.exam_date)
    setError(undefined)
  }

  return (
    <KeyFigure label="Examen final" value={Math.max(days, 0)} unit={days < 2 ? 'jour' : 'jours'}>
      {editing ? (
        <div className="subject-exam-edit">
          <input
            type="date"
            className="field mono"
            aria-label="Date de l'examen"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          <span className="hint">
            L'examen final et celui de mi-parcours suivent la nouvelle date, tant qu'ils ne
            sont pas commencés.
          </span>
          {error && <Notice>{error}</Notice>}
          <div className="actions">
            <button
              type="button"
              className="button secondary"
              disabled={!value || value === subject.exam_date || saving}
              onClick={() => void save()}
            >
              Enregistrer
            </button>
            <button type="button" className="button ghost" onClick={cancel}>
              Annuler
            </button>
          </div>
        </div>
      ) : (
        <span className="subject-exam">
          <span className="hint">{days < 0 ? `${examDate}, déjà passé` : examDate}</span>
          <button
            type="button"
            className="button ghost subject-exam-change"
            onClick={() => setEditing(true)}
          >
            Changer
          </button>
        </span>
      )}
    </KeyFigure>
  )
}

/** Rétention and Temps passé: the answers right on questions asked again 7 days or
 *  more after, and the time of the sessions, since the start of the subject. */
function FigureTiles({ figures }: { figures: SubjectFigures }) {
  const { retention } = figures
  const [time, unit] = timeFigure(figures.minutes)
  return (
    <>
      <KeyFigure
        label="Rétention"
        value={retention.given ? retention.percent : '—'}
        unit={retention.given ? '%' : undefined}
        context={
          retention.given
            ? `${retention.right} justes sur ${retention.given}, revues après 7 jours ou plus`
            : 'Mesurée sur les questions revues après 7 jours ou plus'
        }
      />
      <KeyFigure label="Temps passé" value={time} unit={unit} context="depuis le début" />
    </>
  )
}

/** Where the notions of a chapter stand, in a few words; '' before they are asked. */
function notionsText(summary: ChapterSummary | undefined): string {
  if (!summary) return ''
  if (summary.notions > 0) return `Notions étudiées : ${summary.studied} / ${summary.notions}`
  switch (summary.preparation) {
    case 'done':
      return 'Notions proposées, à valider'
    case 'pending':
    case 'running':
      return 'Notions en préparation'
    case 'failed':
      return 'Notions à redemander'
    default:
      return ''
  }
}

/** "12 pages de schémas décrites sur 26", or "26 pages de schémas décrites". */
function describedText({ to_describe, described }: DescriptionCount): string {
  const done = described < 2 ? 'décrite' : 'décrites'
  if (described === to_describe) return `${count(to_describe, 'page')} de schémas ${done}`
  return `${count(described, 'page')} de schémas ${done} sur ${to_describe}`
}

/** The file read last, or the first one: free reading goes on where it stopped (R37). */
function lastRead(subject: Subject): Resource | undefined {
  const read = subject.resources.filter((resource) => resource.read_at !== null)
  read.sort((a, b) => (b.read_at ?? '').localeCompare(a.read_at ?? ''))
  return read[0] ?? subject.resources[0]
}
