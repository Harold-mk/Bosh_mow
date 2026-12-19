import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import {
  type Confidence,
  type Exam,
  type ExamQuestion,
  getExam,
  handInExam,
  messageOf,
  saveExamAnswer,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { evaluationTitle } from '../../evaluations.ts'
import { count, duration } from '../../format.ts'
import { French, OriginalToggle, useFrench, useShown } from '../../french.tsx'
import { useChime } from '../../sound.ts'
import { notForShortcuts } from '../../study.ts'
import { Chrono } from '../session/Chrono.tsx'
import { FocusHeader } from '../session/FocusHeader.tsx'

const LETTERS = ['A', 'B', 'C', 'D']
const LEVELS: { confidence: Confidence; name: string; dots: number }[] = [
  { confidence: 'sure', name: 'Sûr', dots: 3 },
  { confidence: 'hesitant', name: 'Hésitant', dots: 2 },
  { confidence: 'guess', name: 'Au hasard', dots: 1 },
]
const TYPING_MS = 600 // a text is saved once the typing pauses

/** An answer as it stands on screen. */
type Draft = { chosen: number | null; text: string; confidence: Confidence | null }

type Props = {
  exam: Exam // started: with its questions and the answers already saved
  onHandedIn: (exam: Exam, byTheClock: boolean) => void
}

/** The taking (R21): the student moves freely among the questions; each answer is
 *  saved as soon as it is given, its confidence too, which never blocks. At zero, the
 *  copy is handed in as it stands. Quitter leaves it, its clock still running. */
export function Taking({ exam, onHandedIn }: Props) {
  const { questions } = exam
  const [drafts, setDrafts] = useState(() => initialDrafts(exam))
  const [index, setIndex] = useState(0)
  const [confirming, setConfirming] = useState(false) // to hand in
  const [leaving, setLeaving] = useState(false) // to quit, the clock still running
  const [problem, setProblem] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [deadline] = useState(() => Date.now() + (exam.seconds_left ?? 0) * 1000)
  const [now, setNow] = useState(() => Date.now())
  const latest = useRef(drafts) // read by a save when it runs: always the last answer
  const timers = useRef(new Map<number, number>()) // texts waiting for a pause
  const saves = useRef(Promise.resolve()) // one at a time, in the order given
  const handingIn = useRef(false)
  const navigate = useNavigate()

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const left = Math.max(0, Math.ceil((deadline - now) / 1000))
  useChime(left === 0) // « Son à la fin des chronos »

  const atZero = useEffectEvent(() => void handIn(true))
  useEffect(() => {
    if (left === 0) atZero()
  }, [left])

  /** Change an answer on screen, then save it: at once, or once the typing pauses. */
  function change(questionId: number, changed: Partial<Draft>, later = false) {
    latest.current = {
      ...latest.current,
      [questionId]: { ...latest.current[questionId], ...changed },
    }
    setDrafts(latest.current)
    window.clearTimeout(timers.current.get(questionId))
    if (later) {
      timers.current.set(
        questionId,
        window.setTimeout(() => void save(questionId), TYPING_MS),
      )
    } else {
      void save(questionId)
    }
  }

  function save(questionId: number): Promise<void> {
    window.clearTimeout(timers.current.get(questionId))
    timers.current.delete(questionId)
    const saving = saves.current.then(() => {
      const draft = latest.current[questionId]
      return saveExamAnswer({
        question_id: questionId,
        chosen_option: draft.chosen,
        text: draft.text.trim() || null,
        confidence: draft.confidence,
      })
    })
    saves.current = saving.catch(() => {}) // the next save waits, whatever happened
    return saving.then(
      () => setProblem(undefined),
      (reason: unknown) => notSaved(reason),
    )
  }

  /** A save refused: the copy may have been handed in at zero, by the server. */
  async function notSaved(reason: unknown) {
    try {
      const read = await getExam(exam.id)
      if (read.state !== 'started') {
        onHandedIn(read, true)
        return
      }
    } catch {
      // the server cannot be read: say why the answer was not saved
    }
    setProblem(`Ta réponse n'est pas enregistrée : ${messageOf(reason)}`)
  }

  /** The texts still waiting for a pause, saved before leaving their question. */
  function saveWaiting(): Promise<void> {
    return Promise.all([...timers.current.keys()].map(save)).then(() => {})
  }

  function go(to: number) {
    void saveWaiting()
    setConfirming(false)
    setLeaving(false)
    setIndex(to)
  }

  async function leave() {
    await saveWaiting()
    navigate('/evaluations')
  }

  async function handIn(byTheClock: boolean) {
    if (handingIn.current) return
    handingIn.current = true
    setBusy(true)
    await saveWaiting()
    try {
      onHandedIn(await handInExam(exam.id), byTheClock)
    } catch (reason) {
      setProblem(messageOf(reason))
      handingIn.current = false
      setBusy(false)
    }
  }

  const missing = questions.filter((question) => !isAnswered(drafts[question.id])).length
  function askHandIn() {
    setLeaving(false)
    if (missing > 0) setConfirming(true)
    else void handIn(false)
  }

  const question = questions[index]
  // The French of the whole evaluation (T9), looked for once: moving waits for nothing.
  const shown = useFrench(
    questions.flatMap((one) => [
      one.statement,
      one.case,
      one.data,
      ...one.options.map((option) => option.text),
    ]),
  )
  const draft = drafts[question.id]
  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (notForShortcuts(event) || busy) return
    const option = question.options[LETTERS.indexOf(event.key.toUpperCase())]
    if (option) change(question.id, { chosen: option.number })
    const level = LEVELS[['1', '2', '3'].indexOf(event.key)]
    if (level) change(question.id, { confidence: level.confidence })
  })
  useEffect(() => {
    const listener = (event: KeyboardEvent) => onKey(event)
    document.addEventListener('keydown', listener)
    return () => document.removeEventListener('keydown', listener)
  }, [])

  const last = index === questions.length - 1
  const practicalName = exam.kind === 'chapter' ? 'problème' : 'épreuve pratique'
  return (
    <>
      <FocusHeader
        label={`Évaluation · ${evaluationTitle(exam)}`}
        action={
          <span className="exam-header-end">
            <span className="label exam-closed">
              <Icon name="lock" size={16} />
              Cours et assistant fermés pendant l'évaluation
            </span>
            <button
              type="button"
              className="button ghost"
              disabled={busy}
              onClick={() => {
                setConfirming(false)
                setLeaving(true)
              }}
            >
              Quitter
            </button>
          </span>
        }
      />
      <main className="focus-main">
        <French.Provider value={shown}>
          <section className="card session-card" aria-label="Question">
            {problem && <Notice>{problem}</Notice>}
            <div className="question-head">
              <span className="label">
                Question {question.number} sur {questions.length}
                {question.practical && ` · ${practicalName}`}
              </span>
              <span className="question-head-end">
                <OriginalToggle shown={shown} />
                <span className="label mono">{count(question.points, 'point')}</span>
              </span>
            </div>
            <div
              className={
                shown.waiting(question.statement) ? 'statement translating' : 'statement'
              }
            >
              <h1 lang={shown.lang(question.statement)}>{shown.text(question.statement)}</h1>
            </div>
            {(question.case || question.data) && (
              <ExamCase caseText={question.case} data={question.data} />
            )}
            <Answer
              key={question.id}
              question={question}
              draft={draft}
              onChange={(changed, later) => change(question.id, changed, later)}
              onLeave={() => timers.current.has(question.id) && void save(question.id)}
            />
            <div role="radiogroup" aria-labelledby="confidence-question" className="confidence">
              <span id="confidence-question" className="confidence-question">
                À quel point es-tu sûr de ta réponse ?
              </span>
              <div className="levels">
                {LEVELS.map((level, k) => (
                  <button
                    key={level.confidence}
                    type="button"
                    role="radio"
                    aria-checked={draft.confidence === level.confidence}
                    className="level"
                    onClick={() => change(question.id, { confidence: level.confidence })}
                  >
                    <span className="gauge" aria-hidden="true">
                      {[0, 1, 2].map((dot) => (
                        <span key={dot} className={dot < level.dots ? 'on' : undefined} />
                      ))}
                    </span>
                    {level.name}
                    <span className="shortcut" aria-hidden="true">
                      {k + 1}
                    </span>
                  </button>
                ))}
              </div>
            </div>
            <div className="actions exam-moves">
              {last ? (
                <button
                  type="button"
                  className="button primary"
                  disabled={busy}
                  onClick={askHandIn}
                >
                  Rendre la copie
                </button>
              ) : (
                <button type="button" className="button primary" onClick={() => go(index + 1)}>
                  Question suivante
                </button>
              )}
              {index > 0 && (
                <button type="button" className="button ghost" onClick={() => go(index - 1)}>
                  Question précédente
                </button>
              )}
            </div>
            {leaving && (
              <div role="alertdialog" aria-label="Quitter l'évaluation" className="exam-confirm">
                <span>
                  <strong>Le temps continue de courir, même app fermée.</strong> Tes réponses
                  sont enregistrées : tu peux reprendre depuis Évaluations tant qu'il reste du
                  temps. À zéro, ta copie est rendue telle quelle.
                </span>
                <div className="actions">
                  <button type="button" className="button secondary" onClick={() => void leave()}>
                    Quitter quand même
                  </button>
                  <button type="button" className="button ghost" onClick={() => setLeaving(false)}>
                    Revenir aux questions
                  </button>
                </div>
              </div>
            )}
            {confirming && (
              <div role="alertdialog" aria-label="Rendre la copie" className="exam-confirm">
                <span>
                  <strong>
                    {missing > 1
                      ? `${missing} questions sont restées sans réponse.`
                      : '1 question est restée sans réponse.'}
                  </strong>{' '}
                  {missing > 1 ? 'Elles compteront' : 'Elle comptera'} zéro. Rendre la copie quand
                  même ?
                </span>
                <div className="actions">
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy}
                    onClick={() => void handIn(false)}
                  >
                    Rendre quand même
                  </button>
                  <button
                    type="button"
                    className="button ghost"
                    onClick={() => setConfirming(false)}
                  >
                    Revenir aux questions
                  </button>
                </div>
              </div>
            )}
          </section>
        </French.Provider>
        <aside className="card session-side" aria-label="Temps et questions">
          <Chrono
            left={left}
            total={exam.minutes * 60}
            label={`restantes sur ${duration(exam.minutes)}`}
          />
          <div className="exam-questions">
            <span className="label">
              {questions.length - missing} / {questions.length} répondues
            </span>
            <div className="exam-grid">
              {questions.map((asked, k) => (
                <button
                  key={asked.id}
                  type="button"
                  aria-label={`Aller à la question ${asked.number}`}
                  aria-current={k === index ? 'step' : undefined}
                  className={isAnswered(drafts[asked.id]) ? 'answered' : undefined}
                  onClick={() => go(k)}
                >
                  {asked.number}
                </button>
              ))}
            </div>
            <span className="hint">Gris foncé : répondue. Noir : question affichée.</span>
          </div>
          <button type="button" className="button ghost" disabled={busy} onClick={askHandIn}>
            Rendre la copie
          </button>
        </aside>
      </main>
    </>
  )
}

type AnswerProps = {
  question: ExamQuestion
  draft: Draft
  onChange: (changed: Partial<Draft>, later?: boolean) => void
  onLeave: () => void // a field left: its text waiting for a pause is saved at once
}

/** The case of a practical test and its data (R21), in French once translated (T9):
 *  the same in the evaluation and in its correction. */
export function ExamCase({ caseText, data }: { caseText: string | null; data: string | null }) {
  const shown = useShown()
  return (
    <div className="exam-case">
      {caseText && <p lang={shown.lang(caseText)}>{shown.text(caseText)}</p>}
      {data && (
        <pre className="mono" lang={shown.lang(data)}>
          {shown.text(data)}
        </pre>
      )}
    </div>
  )
}

/** The answer to a question: an option, a value or a short answer, or a written one. */
function Answer({ question, draft, onChange, onLeave }: AnswerProps) {
  const shown = useShown()
  if (question.format === 'mcq') {
    return (
      <div role="radiogroup" aria-label="Propositions" className="options">
        {question.options.map((option, k) => (
          <button
            key={option.number}
            type="button"
            role="radio"
            aria-checked={draft.chosen === option.number}
            className="option"
            onClick={() => onChange({ chosen: option.number })}
          >
            <span className="option-key">{LETTERS[k]}</span>
            <span lang={shown.lang(option.text)}>{shown.text(option.text)}</span>
          </button>
        ))}
      </div>
    )
  }
  if (question.format === 'open') {
    return (
      <div className="answer-text">
        <label htmlFor="exam-text" className="label">
          {question.practical ? 'Ta réponse et ta démarche' : 'Ta réponse'}
        </label>
        <textarea
          id="exam-text"
          className="field"
          rows={question.practical ? 8 : 5}
          autoFocus
          placeholder={
            question.practical
              ? 'Écris ta démarche étape par étape, puis ton résultat…'
              : 'Explique avec tes mots…'
          }
          value={draft.text}
          onChange={(event) => onChange({ text: event.target.value }, true)}
          onBlur={onLeave}
        />
        <span className="hint">
          Notée sur {count(question.points, 'point')}
          {question.practical
            ? ' : chaque étape juste a les siens.'
            : ', selon des critères affichés avec la correction.'}
        </span>
      </div>
    )
  }
  const value = question.format === 'value'
  return (
    <div className="answer-line">
      <label htmlFor="exam-line" className="label">
        {value ? 'Ta valeur' : 'Ta réponse'}
      </label>
      <input
        id="exam-line"
        className={`field${value ? ' mono' : ''}`}
        type="text"
        autoComplete="off"
        spellCheck={false}
        autoFocus
        placeholder={value ? 'Un nombre, par exemple 2,5' : 'Un mot ou une courte expression'}
        value={draft.text}
        onChange={(event) => onChange({ text: event.target.value }, true)}
        onBlur={onLeave}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur() // then 1, 2 or 3
        }}
      />
    </div>
  )
}

function initialDrafts(exam: Exam): Record<number, Draft> {
  const saved = new Map(exam.answers.map((answer) => [answer.question_id, answer]))
  return Object.fromEntries(
    exam.questions.map((question) => {
      const answer = saved.get(question.id)
      const draft: Draft = {
        chosen: answer?.chosen_option ?? null,
        text: answer?.text ?? '',
        confidence: answer?.confidence ?? null,
      }
      return [question.id, draft]
    }),
  )
}

function isAnswered(draft: Draft): boolean {
  return draft.chosen !== null || draft.text.trim() !== ''
}
