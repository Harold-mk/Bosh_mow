import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  askExercises,
  askQuestions,
  type ChapterView,
  type ExerciseSummary,
  getChapter,
  getSubject,
  getUserQuestions,
  messageOf,
  type Notion,
  type QuestionSummary,
  reportQuestion,
  type Resource,
  type Subject,
  type TaskState,
  type UserQuestion,
  writeOnChapter,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { KeyFigure } from '../../components/KeyFigure.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { Segmented } from '../../components/Segmented.tsx'
import { count, pagesOf } from '../../format.ts'
import { OriginalToggle, useFrench } from '../../french.tsx'
import './ChapterScreen.css'
import { NotionsProposal } from './NotionsProposal.tsx'
import { QuestionForm, WrittenList } from './WrittenQuestions.tsx'

const FOLLOW_MS = 3000 // how often to look again while Claude writes questions
const FORMATS = { mcq: 'QCM', value: 'Valeur', short: 'Réponse courte', open: 'Question ouverte' }
const KINDS = { worked: 'Exemple résolu', completion: 'À compléter', solo: 'Problème seul' }

/** Chapitre: the notions of a chapter (R3), their questions and their exercises. Before
 *  the notions are validated, Claude's proposal; after, the writing of their questions
 *  (T2) and exercises (T3), "Signaler", and the questions the student writes (T4). */
export function ChapterScreen() {
  const params = useParams()
  const subjectId = Number(params.subjectId)
  const number = Number(params.number)
  const [subject, setSubject] = useState<Subject>()
  const [chapter, setChapter] = useState<ChapterView>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    Promise.all([getSubject(subjectId), getChapter(subjectId, number)]).then(
      ([found, view]) => {
        setSubject(found)
        setChapter(view)
      },
      (reason: unknown) => setError(messageOf(reason)),
    )
  }, [subjectId, number])

  // While Claude writes questions or exercises, the page looks again every few seconds.
  const writing =
    chapter?.notions.some(
      (notion) => onItsWay(notion.writing) || onItsWay(notion.exercise_writing),
    ) ?? false
  useEffect(() => {
    if (!writing) return
    const timer = window.setInterval(() => {
      // Only a follow-up: if a look fails, the next one tries again.
      getChapter(subjectId, number).then(setChapter, () => {})
    }, FOLLOW_MS)
    return () => window.clearInterval(timer)
  }, [writing, subjectId, number])

  const parents = [
    { label: 'Mes matières', to: '/matieres' },
    ...(subject ? [{ label: subject.name, to: `/matieres/${subjectId}` }] : []),
  ]
  if (error) {
    return (
      <>
        <PageHeader parents={parents} title="Chapitre" crumb={`Chapitre ${number}`} />
        <Notice>{error}</Notice>
      </>
    )
  }
  if (!subject || !chapter) return null
  // The next notion to study, once Claude has written its questions.
  const next = chapter.notions.find(
    (notion) => !notion.studied && notion.questions.some((question) => !question.reported),
  )
  const started = chapter.notions.some((notion) => notion.studied)
  const source = subject.chapters[number - 1]?.sources[0] // where the chapter starts
  return (
    <>
      <PageHeader
        parents={parents}
        title={chapter.title}
        crumb={`Chapitre ${number}`}
        action={
          <div className="actions">
            {source && (
              <Link
                to={`/lecteur/${source.resource_id}?from=${source.first_page}&to=${source.last_page}`}
                className="button secondary"
              >
                Lire le chapitre
              </Link>
            )}
            {next && (
              <Link to={`/notion/${next.id}`} className="button primary">
                {started ? 'Continuer' : 'Commencer'} : {chapter.number}.{next.number}{' '}
                {next.title}
              </Link>
            )}
          </div>
        }
      />
      {chapter.notions.length > 0 ? (
        <ChapterNotions
          subjectId={subjectId}
          chapter={chapter}
          files={subject.resources}
          onChange={setChapter}
        />
      ) : (
        <NotionsProposal
          subjectId={subjectId}
          chapter={chapter}
          files={subject.resources}
          onValidated={setChapter}
        />
      )}
    </>
  )
}

type Props = {
  subjectId: number
  chapter: ChapterView
  files: Resource[]
  onChange: (chapter: ChapterView) => void
}

/** The validated notions, then every question and exercise of the chapter with
 *  "Signaler", and the questions the student wrote (T4). */
function ChapterNotions({ subjectId, chapter, files, onChange }: Props) {
  const [search] = useSearchParams()
  const [error, setError] = useState<string>()
  const [written, setWritten] = useState<UserQuestion[]>([])
  const [tab, setTab] = useState(search.get('questions') === 'mine' ? 'mine' : 'all')
  const [writing, setWriting] = useState(false) // the form "Créer une question" is open
  const { notions } = chapter
  const studied = notions.filter((notion) => notion.studied).length
  const next = notions.find((notion) => !notion.studied)
  const questions = notions.flatMap((notion) =>
    notion.questions.map((question) => ({ question, notion })),
  )
  const reported = questions.filter(({ question }) => question.reported).length
  const due = questions.filter(({ question }) => question.due)
  const exercises = notions.flatMap((notion) =>
    notion.exercises.map((exercise) => ({ exercise, notion })),
  )
  const reportedExercises = exercises.filter(({ exercise }) => exercise.reported).length
  const exercisesAsked =
    exercises.length > 0 || notions.some((notion) => notion.exercise_writing !== null)
  const several = new Set(notions.map((notion) => notion.resource_id)).size > 1
  const added = written.filter((one) => one.status === 'added').length
  // The French of the questions and exercises (T9); none for the student's own (T4).
  const shown = useFrench([
    ...questions.flatMap(({ question }) => (question.written ? [] : [question.statement])),
    ...exercises.map(({ exercise }) => exercise.statement),
  ])

  useEffect(() => {
    getUserQuestions(subjectId, chapter.number).then(setWritten, (reason: unknown) =>
      setError(messageOf(reason)),
    )
  }, [subjectId, chapter.number])

  // While Claude completes a question written by the student, the list looks again.
  const completing = written.some((one) => one.status === 'waiting')
  useEffect(() => {
    if (!completing) return
    const timer = window.setInterval(() => {
      getUserQuestions(subjectId, chapter.number).then(setWritten, () => {})
    }, FOLLOW_MS)
    return () => window.clearInterval(timer)
  }, [completing, subjectId, chapter.number])

  /** Show the chapter and the questions written as they now are. */
  async function refresh() {
    const [view, questions] = await Promise.all([
      getChapter(subjectId, chapter.number),
      getUserQuestions(subjectId, chapter.number),
    ])
    onChange(view)
    setWritten(questions)
  }

  /** Do something, then show the chapter as it now is. */
  async function act(action: () => Promise<unknown>) {
    try {
      setError(undefined)
      await action()
      await refresh()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  return (
    <>
      <div className="key-figures">
        <KeyFigure
          label="Notions"
          value={studied}
          unit={`/ ${notions.length}`}
          context={next ? `étudiées · prochaine : ${next.title}` : 'étudiées : tout le chapitre'}
        />
        <KeyFigure
          label="Questions"
          value={questions.length - reported}
          context={questionsContext(notions, reported, added)}
        />
        {exercisesAsked && (
          <KeyFigure
            label="Exercices"
            value={exercises.length - reportedExercises}
            context={exercisesContext(notions, reportedExercises)}
          />
        )}
      </div>
      {error && <Notice>{error}</Notice>}
      <section className="card chapter-section">
        <h2>Notions</h2>
        <ol className="chapter-list">
          {notions.map((notion) => {
            const failed = notion.questions.length === 0 && notion.writing?.status === 'failed'
            return (
              <li key={notion.id}>
                <span className="mono chapter-number">
                  {chapter.number}.{notion.number}
                </span>
                <span className="chapter-item">
                  <span className="chapter-item-title">{notion.title}</span>
                  <span className="hint">
                    {pagesOf(
                      files.find((file) => file.id === notion.resource_id),
                      notion.first_page,
                      notion.last_page,
                      several,
                    )}
                    {notion.questions.length > 0 &&
                      ` · ${count(notion.questions.filter((q) => !q.reported).length, 'question')}`}
                    {exercisesHint(notion)}
                  </span>
                  {failed && (
                    <>
                      <span className="hint">L'écriture des questions a échoué.</span>
                      <details className="detail">
                        <summary>Détail</summary>
                        {notion.writing?.error}
                      </details>
                    </>
                  )}
                  <ExercisesTrouble
                    notion={notion}
                    onRetry={() => act(() => askExercises(notion.id))}
                  />
                </span>
                {failed ? (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => act(() => askQuestions(notion.id))}
                  >
                    Réessayer
                  </button>
                ) : (
                  <NotionStatus notion={notion} />
                )}
              </li>
            )
          })}
        </ol>
      </section>
      <section className="card chapter-section">
        <div className="section-head">
          <h2>Questions du chapitre</h2>
          <span className="section-head-end">
            {tab !== 'mine' && <OriginalToggle shown={shown} />}
            {!writing && (
              <button type="button" className="button ghost" onClick={() => setWriting(true)}>
                <Icon name="plus" size={16} />
                Créer une question
              </button>
            )}
          </span>
        </div>
        <Segmented
          label="Filtrer les questions"
          options={[
            { value: 'all', label: 'Toutes', count: questions.length },
            { value: 'due', label: 'À réviser', count: due.length },
            { value: 'mine', label: 'Créées par toi', count: written.length },
          ]}
          value={tab}
          onChange={setTab}
        />
        {writing && (
          <QuestionForm
            onAdd={(statement) =>
              act(async () => {
                await writeOnChapter(subjectId, chapter.number, statement)
                setWriting(false)
                setTab('mine')
              })
            }
            onCancel={() => setWriting(false)}
          />
        )}
        {tab === 'mine' ? (
          <WrittenList
            questions={written}
            notions={notions}
            chapterNumber={chapter.number}
            onChange={refresh}
          />
        ) : (
          <>
            <p className="hint">{listHint(tab, due.length)}</p>
            <ul className="question-list">
              {(tab === 'due' ? due : questions).map(({ question, notion }) => (
                <li key={question.id} className={question.reported ? 'reported' : undefined}>
                  <span className="question-text">
                    <span
                      lang={question.written ? undefined : shown.lang(question.statement)}
                      className={shown.waiting(question.statement) ? 'translating' : undefined}
                    >
                      {shown.text(question.statement)}
                    </span>
                    <span className="chips">
                      <span className="chip">
                        Notion {chapter.number}.{notion.number}
                      </span>
                      <span className="chip">{kind(question)}</span>
                      {question.written && <span className="chip">Créée par toi</span>}
                    </span>
                  </span>
                  {question.reported ? (
                    <span className="hint">Signalée</span>
                  ) : (
                    <button
                      type="button"
                      className="button ghost"
                      title="Retirer cette question des révisions"
                      onClick={() => act(() => reportQuestion(question.id))}
                    >
                      Signaler
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      {exercises.length > 0 && (
        <section className="card chapter-section">
          <div className="section-head">
            <h2>Exercices du chapitre</h2>
            <OriginalToggle shown={shown} />
          </div>
          <p className="hint">
            Après le test de chaque notion : un exemple résolu à lire, un problème à compléter,
            puis des problèmes à résoudre seul, qui reviennent ensuite en révision. Signale
            ceux qui sont faux, ils sortent des séances.
          </p>
          <ul className="question-list">
            {exercises.map(({ exercise, notion }) => (
              <li key={exercise.id} className={exercise.reported ? 'reported' : undefined}>
                <span className="question-text">
                  <span
                    lang={shown.lang(exercise.statement)}
                    className={shown.waiting(exercise.statement) ? 'translating' : undefined}
                  >
                    {shown.text(exercise.statement)}
                  </span>
                  <span className="chips">
                    <span className="chip">
                      Notion {chapter.number}.{notion.number}
                    </span>
                    <span className="chip">{KINDS[exercise.kind]}</span>
                    <span className="chip">{resultOf(exercise)}</span>
                  </span>
                </span>
                {exercise.reported ? (
                  <span className="hint">Signalé</span>
                ) : (
                  <button
                    type="button"
                    className="button ghost"
                    title="Retirer cet exercice des séances"
                    onClick={() => act(() => reportQuestion(exercise.id))}
                  >
                    Signaler
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

type TroubleProps = { notion: Notion; onRetry: () => void }

/** When a notion has no exercises: their writing failed, to ask again; or Claude found
 *  nothing to practise on it, and says why. */
function ExercisesTrouble({ notion, onRetry }: TroubleProps) {
  const state = notion.exercise_writing
  if (notion.exercises.length > 0 || !state) return null
  if (state.status === 'failed') {
    return (
      <>
        <span className="exercises-failed">
          <span className="hint">L'écriture des exercices a échoué.</span>
          <button type="button" className="button ghost" onClick={onRetry}>
            Réessayer
          </button>
        </span>
        <details className="detail">
          <summary>Détail</summary>
          {state.error}
        </details>
      </>
    )
  }
  if (state.status === 'done' && state.none_reason) {
    return (
      <details className="detail">
        <summary>Pourquoi pas d'exercice ?</summary>
        <span lang="en">{state.none_reason}</span>
      </details>
    )
  }
  return null
}

/** The exercises of a notion, after its pages and questions. */
function exercisesHint(notion: Notion): string {
  const state = notion.exercise_writing
  if (notion.exercises.length > 0) {
    return ` · ${count(notion.exercises.filter((e) => !e.reported).length, 'exercice')}`
  }
  if (onItsWay(state)) return " · exercices en cours d'écriture"
  if (state?.status === 'done') return ' · sans exercice'
  return ''
}

/** One line under the number of exercises. */
function exercisesContext(notions: Notion[], reported: number): string {
  const waiting = notions.filter((n) => n.exercises.length === 0 && onItsWay(n.exercise_writing))
  const failed = notions.filter(
    (n) => n.exercises.length === 0 && n.exercise_writing?.status === 'failed',
  )
  if (waiting.length > 0) return `Claude écrit encore ceux de ${count(waiting.length, 'notion')}`
  if (failed.length > 0) return `${count(failed.length, 'notion')} sans exercices : à redemander`
  if (reported > 0) {
    return `${count(reported, 'exercice signalé', 'exercices signalés')}, hors des séances`
  }
  return 'écrits par Claude, 5 par notion'
}

/** How the result of an exercise is given. */
function resultOf(exercise: ExerciseSummary): string {
  return exercise.format === 'value' ? 'Valeur' : 'Réponse écrite'
}

/** Claude is writing, or waits to: the page follows. */
function onItsWay(state: TaskState | null): boolean {
  return state?.status === 'pending' || state?.status === 'running'
}

/** Where a notion stands: its questions being written, then to study, then studied. */
function NotionStatus({ notion }: { notion: Notion }) {
  if (notion.questions.length > 0) {
    return notion.studied ? (
      <span className="notion-status">Étudiée</span>
    ) : (
      <span className="notion-status next">À étudier</span>
    )
  }
  const { writing } = notion
  if (writing?.status === 'pending' && writing.error) {
    return <span className="notion-status">En attente de Claude</span>
  }
  if (writing) return <span className="notion-status">Questions en cours d'écriture</span>
  return <span className="notion-status">Sans questions</span>
}

/** One line under the number of questions. */
function questionsContext(notions: Notion[], reported: number, written: number): string {
  const waiting = notions.filter((n) => n.questions.length === 0 && n.writing?.status !== 'failed')
  const failed = notions.filter((n) => n.questions.length === 0 && n.writing?.status === 'failed')
  if (waiting.length > 0) return `Claude écrit encore celles de ${count(waiting.length, 'notion')}`
  if (failed.length > 0) return `${count(failed.length, 'notion')} sans questions : à redemander`
  if (reported > 0) {
    return `${count(reported, 'question signalée', 'questions signalées')}, hors des révisions`
  }
  if (written > 0) return `dont ${count(written, 'créée par toi', 'créées par toi')}`
  return 'écrites par Claude, 7 par notion'
}

/** What a list of questions shows: all of them, or those of the daily queue. */
function listHint(tab: string, due: number): string {
  if (tab !== 'due') {
    return 'Claude les écrit sans que tu les relises une à une : signale celles qui sont fausses, elles sortent des révisions.'
  }
  return due > 0
    ? 'Elles sont dans ta file du jour : tu les reverras à ta prochaine séance.'
    : "Aucune question de ce chapitre n'est à revoir pour l'instant."
}

function kind(question: QuestionSummary): string {
  return question.role === 'pretest' ? 'Prétest' : FORMATS[question.format]
}
