import { useState } from 'react'
import { Link } from 'react-router'
import { messageOf, type UserQuestion, writeOnPassage } from '../../api.ts'
import { Notice } from '../../components/Notice.tsx'

const QUOTED = 220 // characters of the passage shown above the question

type Props = {
  resourceId: number
  page: number
  passage: string
  x: number // where it opens in the reader
  y: number
  link?: (question: UserQuestion) => string // free reading: the page where it is reviewed
  onClose: () => void
}

/** "Créer une question" on a passage (T4, R35): Claude completes it in the background,
 *  and the student reviews it on the page of its chapter before it enters the reviews. */
export function QuestionWriter({ resourceId, page, passage, x, y, link, onClose }: Props) {
  const [statement, setStatement] = useState('')
  const [created, setCreated] = useState<UserQuestion>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const quoted = passage.length > QUOTED ? `${passage.slice(0, QUOTED).trimEnd()}…` : passage

  async function create() {
    if (!statement.trim() || busy) return
    setBusy(true)
    setError(undefined)
    try {
      setCreated(await writeOnPassage(resourceId, { statement: statement.trim(), page, passage }))
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-label="Créer une question"
      className="question-writer"
      style={{ left: x, top: y }}
      onMouseDown={(event) => event.stopPropagation()}
      onMouseUp={(event) => event.stopPropagation()}
      // Its keys stay in it: Escape closes it, not the reader over a session.
      onKeyDown={(event) => {
        event.stopPropagation()
        if (event.key === 'Escape') onClose()
      }}
      onKeyUp={(event) => event.stopPropagation()}
    >
      <span className="label">Créer une question sur ce passage</span>
      <blockquote className="writer-passage">« {quoted} »</blockquote>
      {created ? (
        <>
          <p>
            Question créée. Claude rédige sa réponse attendue : tu la reliras sur la page du
            chapitre {created.chapter_number}, dans « Créées par toi », avant qu'elle entre
            dans ta file.
          </p>
          <div className="actions">
            {link && (
              <Link to={link(created)} className="button secondary">
                Voir mes questions
              </Link>
            )}
            <button type="button" className="button ghost" onClick={onClose}>
              Fermer
            </button>
          </div>
        </>
      ) : (
        <>
          <textarea
            className="field"
            rows={3}
            autoFocus
            aria-label="Ta question"
            placeholder="Ta question sur ce passage"
            value={statement}
            onChange={(event) => setStatement(event.target.value)}
          />
          {error && <Notice>{error}</Notice>}
          <span className="hint">
            L'IA rédige la réponse attendue à partir du cours. Tu la reliras avant qu'elle
            entre dans ta file.
          </span>
          <div className="actions">
            <button
              type="button"
              className="button primary"
              disabled={!statement.trim() || busy}
              onClick={() => void create()}
            >
              Créer
            </button>
            <button type="button" className="button ghost" onClick={onClose}>
              Annuler
            </button>
          </div>
        </>
      )}
    </div>
  )
}
