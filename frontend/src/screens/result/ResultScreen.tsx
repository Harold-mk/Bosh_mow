import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import {
  type Exam,
  getExam,
  getResult,
  type Level,
  messageOf,
  type ObjectiveStatus,
  type Report,
} from '../../api.ts'
import { Notice } from '../../components/Notice.tsx'
import { evaluationTitle } from '../../evaluations.ts'
import { count, weekdayDate } from '../../format.ts'
import { ReaderOverlay } from '../reader/ReaderOverlay.tsx'
import { FocusHeader } from '../session/FocusHeader.tsx'
import '../session/SessionScreen.css'
import { Corrections } from './Corrections.tsx'
import './ResultScreen.css'

const READ_EVERY_MS = 3000 // how often the result is read while a contest is judged
const LEVELS: Record<Level, string> = {
  recall: 'Restituer',
  explain: 'Expliquer',
  apply: 'Appliquer',
  analyze: 'Analyser',
}
const STATUSES: Record<ObjectiveStatus, string> = {
  acquired: 'Acquis',
  in_progress: 'En cours',
  not_acquired: 'Non acquis',
}
const CONFIDENCES = { sure: 'Sûr', hesitant: 'Hésitant', guess: 'Au hasard' }

/** The result of an evaluation graded (R23), after the Examen mockup: the mark and the
 *  verdict, what follows, the objectives, the chapters, the levels and the calibration,
 *  then the correction of each question, the mistakes made while sure first, and the
 *  contest of a question (T8). */
export function ResultScreen() {
  const { evaluationId } = useParams()
  const id = Number(evaluationId)
  const navigate = useNavigate()
  const [exam, setExam] = useState<Exam>()
  const [report, setReport] = useState<Report>()
  const [error, setError] = useState<string>()
  const [course, setCourse] = useState<{ resourceId: number; page: number }>()

  useEffect(() => {
    async function load() {
      const read = await getExam(id)
      // Not graded yet: the exam screen shows where it stands.
      if (read.state !== 'graded') {
        navigate(`/evaluations/${id}`, { replace: true })
        return
      }
      setExam(read)
      setReport(await getResult(id))
    }
    load().catch((reason: unknown) => setError(messageOf(reason)))
  }, [id, navigate])

  // A contest judged by Claude in the background: the result is read until it is.
  const judging = report?.questions.some((question) => question.contest?.status === 'pending')
  useEffect(() => {
    if (!judging) return
    const timer = setInterval(() => {
      // Only a wait: a failed reading is tried again at the next turn.
      getResult(id).then(setReport, () => {})
    }, READ_EVERY_MS)
    return () => clearInterval(timer)
  }, [id, judging])

  return (
    <div className="focus result-page">
      <FocusHeader label={exam ? `Évaluation · ${evaluationTitle(exam)}` : 'Évaluation'} />
      {error && (
        <div className="result-sheet">
          <Notice>{error}</Notice>
        </div>
      )}
      {exam && report && (
        <main className="result-sheet">
          <div className="result-top">
            <section className="card result-score" aria-label="Note">
              <span className="label">Résultat</span>
              <span className="result-percent mono">
                {report.total.percent}
                <span className="result-percent-unit">%</span>
              </span>
              <span className="hint">
                {report.total.points} / {count(report.total.out_of, 'point')} · seuil de
                validation : 80 %
              </span>
            </section>
            <Verdict exam={exam} report={report} />
          </div>
          {report.objectives.length > 0 && (
            <section className="card result-section">
              <h2>Objectifs</h2>
              <ul className="result-lines">
                {report.objectives.map((objective) => (
                  <li key={objective.text}>
                    <span className={`objective-mark ${objective.status}`} aria-hidden="true" />
                    <span>{objective.text}</span>
                    <span className="mono">
                      {objective.score.points} / {objective.score.out_of}
                    </span>
                    <span className="result-status">{STATUSES[objective.status]}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <div className="result-parts">
            {report.chapters.length > 1 && (
              <section className="card result-section">
                <h2>Par chapitre</h2>
                <ul className="result-lines">
                  {report.chapters.map((chapter) => (
                    <li key={chapter.number}>
                      <span>
                        {chapter.number}. {chapter.title}
                      </span>
                      <span className="mono">{chapter.score.percent} %</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <section className="card result-section">
              <h2>Par niveau</h2>
              <ul className="result-lines">
                {report.levels.map(({ level, score }) => (
                  <li key={level}>
                    <span>{LEVELS[level]}</span>
                    <span className="mono">
                      {score.points} / {score.out_of}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
            <section className="card result-section">
              <h2>Calibrage</h2>
              {report.calibration.length === 0 ? (
                <p className="hint">Aucune confiance indiquée.</p>
              ) : (
                <ul className="result-lines">
                  {report.calibration.map((line) => (
                    <li key={line.confidence}>
                      <span>{CONFIDENCES[line.confidence]}</span>
                      <span className="mono">
                        {line.right} juste{line.right > 1 ? 's' : ''} sur {line.given}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
          <Corrections
            report={report}
            practicalName={exam.kind === 'chapter' ? 'problème' : 'épreuve pratique'}
            onContested={(questionId, contest) =>
              setReport({
                ...report,
                questions: report.questions.map((question) =>
                  question.id === questionId
                    ? { ...question, contest, can_contest: false }
                    : question,
                ),
              })
            }
            onShowCourse={(resourceId, page) => setCourse({ resourceId, page })}
          />
        </main>
      )}
      {course && (
        <ReaderOverlay
          resourceId={course.resourceId}
          page={course.page}
          backLabel="Revenir au résultat"
          onClose={() => setCourse(undefined)}
        />
      )}
    </div>
  )
}

/** Whether it reaches 80 %, and what follows: the questions missed back in the queue the
 *  next day (R23), a retake (R19, R20), a final's first retest (R24); Claude's summary. */
function Verdict({ exam, report }: { exam: Exam; report: Report }) {
  const sure = report.questions.filter((question) => question.priority).length
  const missed = report.questions.some(
    (question) => question.points < question.out_of && !question.practical,
  )
  return (
    <section className="card result-verdict">
      <h1>{verdictTitle(exam, report)}</h1>
      <p>
        {report.passed ? 'Tu atteins le seuil de 80 %.' : 'Tu es sous le seuil de 80 %.'}
        {report.passed && exam.kind === 'chapter' && ' Le chapitre est validé.'}
        {missed && ' Les questions ratées reviennent dans ta file dès demain.'}
        {report.retake_day && ` ${retakeSentence(exam, report.retake_day)}`}
        {report.retest_day &&
          ` Un premier retest vérifiera ce que tu as retenu le ${weekdayDate(report.retest_day)}.`}
      </p>
      {sure > 0 && (
        <p>
          <strong>À retenir en priorité :</strong>{' '}
          {sure > 1
            ? `${sure} erreurs commises en étant sûr de toi, en tête de la correction.`
            : '1 erreur commise en étant sûr de toi, en tête de la correction.'}
        </p>
      )}
      {report.summary && <p className="result-summary">{report.summary}</p>}
      <div className="actions">
        <Link to="/evaluations" className="button primary">
          Retour aux évaluations
        </Link>
      </div>
    </section>
  )
}

function verdictTitle(exam: Exam, report: Report): string {
  if (!report.passed) return report.retake_day ? 'Rattrapage programmé' : 'Sous le seuil'
  return {
    chapter: 'Chapitre validé',
    midterm: 'Seuil atteint',
    final: 'Examen final réussi',
    retake: 'Rattrapage réussi',
    retest: 'Seuil atteint',
  }[exam.kind]
}

function retakeSentence(exam: Exam, day: string): string {
  const when = weekdayDate(day)
  return exam.kind === 'chapter'
    ? `Un rattrapage sur les notions ratées est prévu le ${when}.`
    : `Un rattrapage centré sur les objectifs pas encore acquis est prévu le ${when}.`
}
