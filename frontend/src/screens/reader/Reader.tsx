import { Fragment, lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import {
  addHighlight,
  askAssistant,
  type Conversation,
  countReading,
  getConversation,
  getHighlights,
  getNotionEnds,
  getOutline,
  getResource,
  getSubject,
  type Heading,
  type Highlight,
  messageOf,
  type NewHighlight,
  type NotionEnd,
  openConversation,
  removeHighlight,
  type ResourceView,
  savePosition,
  startReading,
  type Subject,
} from '../../api.ts'
import { Icon } from '../../components/Icon.tsx'
import { Notice } from '../../components/Notice.tsx'
import { fileSummary } from '../../format.ts'
import { AssistantPanel } from './AssistantPanel.tsx'
import { NotionEndCard } from './NotionEndCard.tsx'
import { QuestionWriter } from './QuestionWriter.tsx'
import type { Target } from './pageScroll.ts'
import { clearHighlights, drawHighlights, overlapping, selectedPassages } from './passages.ts'
import './Reader.css'
import { TextPages } from './TextPages.tsx'

// PDF.js weighs as much as the rest of the app: loaded when a PDF is opened.
const PdfPages = lazy(() => import('./PdfPages.tsx'))

const ZOOM = { least: 80, most: 150, step: 10 } // in % of the width of the reader
const SAVE_AFTER = 1500 // ms on a page before it is noted as the last one read
const TICK = 15 // seconds between two counts of the reading time
const IDLE = 180 // seconds without a move: the student is not reading any more
const MENU_WIDTH = 440 // px, about: the menu of a passage stays within the reader
const WRITER_WIDTH = 360 // px: the window where a question is written on a passage
const WRITER_HEIGHT = 300 // px, about: it stays within the reader

/** Where the reader opens: a page, or the last page read within some pages (a
 *  chapter), or, with neither, the last page read of the file (R37). */
export type Opening = { page?: number; within?: [number, number] }

type Props = {
  resourceId: number
  opening?: Opening
  back?: { label: string; onClick: () => void } // over a session: the way back to it
  free?: boolean // free reading (R37): its page and its time are noted
  assistant?: boolean // false over a pretest or a test: no assistant (R34)
}

/** The selection, and what can be done with it, above it; `below` is under it. */
type Selected = {
  x: number
  y: number
  below: number
  passages: NewHighlight[]
  highlighted: Highlight[]
}

/** A question being written on a passage (T4), where it opens. */
type Writing = { x: number; y: number; page: number; passage: string }

/** Lecteur: a file as it is (R4), its outline and its pages, under a bar that always
 *  says where the reading is. A passage selected can be explained by the assistant
 *  (T10, R30), highlighted, or made into a question (R37, T4); in free reading, each
 *  notion studied ends with a few questions (R37). */
export function Reader({
  resourceId,
  opening = {},
  back,
  free = false,
  assistant = true,
}: Props) {
  const [shown, setShown] = useState(resourceId) // another file of the subject can be read
  const [file, setFile] = useState<ResourceView>()
  const [subject, setSubject] = useState<Subject>()
  const [outline, setOutline] = useState<Heading[]>([])
  const [current, setCurrent] = useState(opening.page ?? 1)
  const [target, setTarget] = useState<Target>({ page: opening.page ?? 1, at: 0 })
  const [zoom, setZoom] = useState(100)
  const [menu, setMenu] = useState<'outline' | 'files'>()
  const [highlights, setHighlights] = useState<Highlight[]>([])
  const [ends, setEnds] = useState<NotionEnd[]>([]) // free reading: the ends of notions
  const [drawn, setDrawn] = useState(0) // grows each time the text of a page is shown
  const [selected, setSelected] = useState<Selected>()
  const [writing, setWriting] = useState<Writing>()
  const [panel, setPanel] = useState(false) // the assistant is shown
  const [conversation, setConversation] = useState<Conversation>()
  const [error, setError] = useState<string>()
  const pages = useRef<HTMLDivElement>(null)
  const asked = useRef<Opening | undefined>(opening) // for the first file only

  useEffect(() => {
    let stopped = false
    getResource(shown)
      .then((found) =>
        Promise.all([
          found,
          getSubject(found.subject_id),
          getOutline(found.id),
          getHighlights(found.id),
          free ? getNotionEnds(found.id).catch(() => []) : [], // optional: never in the way
        ]),
      )
      .then(
        ([found, owner, headings, saved, notionEnds]) => {
          if (stopped) return
          const start = openingPage(asked.current ?? {}, found.last_page, free)
          asked.current = undefined
          setFile(found)
          setSubject(owner)
          setOutline(headings)
          setHighlights(saved)
          setEnds(notionEnds)
          setCurrent(start)
          setTarget({ page: start, at: Date.now() })
        },
        (reason: unknown) => {
          if (!stopped) setError(messageOf(reason))
        },
      )
    return () => {
      stopped = true
    }
  }, [shown, free])

  // The highlights are drawn again as the pages show their text.
  useEffect(() => {
    if (pages.current) drawHighlights(pages.current, highlights)
  }, [highlights, drawn])
  useEffect(() => clearHighlights, [])

  // The menu of a passage goes when its selection does: by a click elsewhere, or with
  // the text of its page, drawn again when the pages narrow (the assistant opened),
  // which the browser does not tell. A click on the menu keeps it (onMouseDown below).
  const followSelection = useCallback(() => {
    const selection = window.getSelection()
    const inPages = selection?.anchorNode && pages.current?.contains(selection.anchorNode)
    if (!selection || selection.isCollapsed || !inPages) setSelected(undefined)
  }, [])
  useEffect(() => {
    document.addEventListener('selectionchange', followSelection)
    return () => document.removeEventListener('selectionchange', followSelection)
  }, [followSelection])
  const onText = useCallback(() => {
    setDrawn((count) => count + 1)
    followSelection()
  }, [followSelection])

  // Free reading: the page read is noted once the student stays on it (R37).
  const fileId = file?.id
  useEffect(() => {
    if (!free || fileId === undefined) return
    const timer = setTimeout(() => savePosition(fileId, current).catch(() => {}), SAVE_AFTER)
    return () => clearTimeout(timer)
  }, [free, fileId, current])

  // Free reading: its time counts while the student moves in the window (R37).
  useEffect(() => {
    if (!free || fileId === undefined) return
    let reading: number | undefined
    let seconds = 0
    let sent = 0
    let moved = Date.now()
    const move = () => {
      moved = Date.now()
    }
    const send = () => {
      if (reading === undefined || seconds === sent) return
      sent = seconds
      countReading(reading, seconds).catch(() => {}) // only statistics
    }
    startReading(fileId).then(
      (started) => (reading = started.id),
      () => {},
    )
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible' && Date.now() - moved < IDLE * 1000) {
        seconds += TICK
      }
      send()
    }, TICK * 1000)
    const events = ['pointermove', 'keydown', 'wheel', 'scroll'] as const
    for (const event of events) window.addEventListener(event, move, true)
    return () => {
      clearInterval(timer)
      for (const event of events) window.removeEventListener(event, move, true)
      send()
    }
  }, [free, fileId])

  /** A passage selected in the pages: the menu of what can be done with it. */
  function select() {
    const selection = window.getSelection()
    const box = pages.current
    if (!box || !selection || selection.isCollapsed || selection.rangeCount === 0) {
      setSelected(undefined)
      return
    }
    const range = selection.getRangeAt(0)
    const passages = selectedPassages(box, range)
    if (passages.length === 0) {
      setSelected(undefined)
      return
    }
    const area = box.getBoundingClientRect()
    const place = range.getBoundingClientRect()
    const above = place.top - area.top - 44
    setSelected({
      x: Math.max(8, Math.min(place.left - area.left, area.width - MENU_WIDTH)),
      y: above >= 4 ? above : place.bottom - area.top + 8,
      below: place.bottom - area.top + 8,
      passages,
      highlighted: passages.flatMap((passage) => overlapping(highlights, passage)),
    })
  }

  /** Highlight the passage, or take away the highlights it touches. */
  async function toggleHighlight() {
    if (!selected || !file) return
    window.getSelection()?.removeAllRanges()
    setSelected(undefined)
    setError(undefined)
    try {
      if (selected.highlighted.length > 0) {
        await Promise.all(selected.highlighted.map((one) => removeHighlight(one.id)))
        const gone = new Set(selected.highlighted.map((one) => one.id))
        setHighlights((all) => all.filter((one) => !gone.has(one.id)))
      } else {
        const added = await Promise.all(
          selected.passages.map((passage) => addHighlight(file.id, passage)),
        )
        setHighlights((all) => [...all, ...added])
      }
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  /** Ask the assistant to explain the passage selected (T10), in its panel. */
  async function explain() {
    if (!selected || !file) return
    const page = selected.passages[0].page
    const passage = selected.passages.map((one) => one.text).join(' ')
    window.getSelection()?.removeAllRanges()
    setSelected(undefined)
    setPanel(true)
    setError(undefined)
    try {
      const opened = await openConversation(file.id, { page, passage })
      await askAssistant(opened.id, 'explain')
      setConversation(await getConversation(opened.id))
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  /** Write a question on the passage selected (T4), in a window under it. */
  function writeQuestion() {
    const box = pages.current
    if (!selected || !box) return
    window.getSelection()?.removeAllRanges()
    setSelected(undefined)
    setWriting({
      x: Math.max(8, Math.min(selected.x, box.clientWidth - WRITER_WIDTH - 8)),
      y: Math.max(8, Math.min(selected.below, box.clientHeight - WRITER_HEIGHT)),
      page: selected.passages[0].page,
      passage: selected.passages.map((passage) => passage.text).join(' '),
    })
  }

  function go(to: number) {
    if (!file) return
    const page = Math.min(Math.max(to, 1), file.page_count)
    setCurrent(page)
    setTarget({ page, at: Date.now() })
    setMenu(undefined)
  }

  function zoomBy(step: number) {
    setZoom((value) => Math.min(ZOOM.most, Math.max(ZOOM.least, value + step)))
    setTarget({ page: current, at: Date.now() }) // the page being read stays in view
  }

  function read(other: number) {
    setMenu(undefined)
    if (other === shown) return
    setFile(undefined)
    setHighlights([])
    setEnds([])
    setWriting(undefined)
    setSelected(undefined)
    setConversation(undefined)
    setShown(other)
  }

  const pdf = file?.kind !== 'markdown'
  const chapter = subject?.chapters.findIndex((one) =>
    one.sources.some(
      (source) =>
        source.resource_id === shown && source.first_page <= current && current <= source.last_page,
    ),
  )
  const heading = outline.findLast((one) => one.page <= current)
  const where =
    subject && chapter !== undefined && chapter >= 0
      ? `Chapitre ${chapter + 1} · ${subject.chapters[chapter].title}`
      : (heading?.title ?? '')
  const after = (page: number) => {
    const here = ends.filter((end) => end.last_page === page)
    return here.length > 0
      ? here.map((end) => <NotionEndCard key={end.notion_id} end={end} />)
      : null
  }
  const previous = pdf ? 'Page précédente' : 'Section précédente'
  const next = pdf ? 'Page suivante' : 'Section suivante'
  const link =
    free && subject
      ? (question: { chapter_number: number }) =>
          `/matieres/${subject.id}/chapitres/${question.chapter_number}?questions=mine`
      : undefined

  return (
    <div className="reader">
      <div role="toolbar" aria-label="Outils de lecture" className="reader-toolbar">
        <button
          type="button"
          className="tool"
          aria-label="Sommaire"
          aria-expanded={menu === 'outline'}
          onClick={() => setMenu(menu === 'outline' ? undefined : 'outline')}
        >
          <Icon name="outline" />
        </button>
        <button
          type="button"
          className="reader-file"
          aria-label="Changer de document"
          aria-expanded={menu === 'files'}
          onClick={() => setMenu(menu === 'files' ? undefined : 'files')}
        >
          <span className="reader-file-text">
            <span className="label">
              {file ? `${pdf ? 'PDF' : 'Markdown'} · ${file.file_name}` : 'Document'}
            </span>
            {where && <span className="reader-where">{where}</span>}
          </span>
          <Icon name="down" size={16} />
        </button>
        <div className="reader-tools">
          <button
            type="button"
            className="tool"
            aria-label={previous}
            title={previous}
            disabled={!file || current <= 1}
            onClick={() => go(current - 1)}
          >
            <Icon name="previous" />
          </button>
          <span className="reader-position">
            {!pdf && <span className="label">Section</span>}
            <span className="mono">{current}</span>
            <span className="mono reader-total">/ {file?.page_count ?? '…'}</span>
          </span>
          <button
            type="button"
            className="tool"
            aria-label={next}
            title={next}
            disabled={!file || current >= file.page_count}
            onClick={() => go(current + 1)}
          >
            <Icon name="next" />
          </button>
          <span className="tool-separator" />
          <button
            type="button"
            className="tool"
            aria-label="Réduire"
            title="Réduire"
            disabled={zoom <= ZOOM.least}
            onClick={() => zoomBy(-ZOOM.step)}
          >
            <Icon name="minus" />
          </button>
          <span className="mono reader-zoom">{zoom} %</span>
          <button
            type="button"
            className="tool"
            aria-label="Agrandir"
            title="Agrandir"
            disabled={zoom >= ZOOM.most}
            onClick={() => zoomBy(ZOOM.step)}
          >
            <Icon name="plus" />
          </button>
          {assistant && (
            <>
              <span className="tool-separator" />
              <button
                type="button"
                className="tool"
                aria-label="Assistant"
                title="Assistant"
                aria-pressed={panel}
                onClick={() => setPanel(!panel)}
              >
                <Icon name="chat" />
              </button>
            </>
          )}
          {back && (
            <>
              <span className="tool-separator" />
              <button type="button" className="button ghost" onClick={back.onClick}>
                {back.label}
              </button>
            </>
          )}
        </div>
        {menu === 'outline' && (
          <Outline title={file?.file_name ?? ''} headings={outline} here={heading} onGo={go} />
        )}
        {menu === 'files' && subject && <Files subject={subject} shown={shown} onRead={read} />}
      </div>
      {error && <Notice>{error}</Notice>}
      <div className="reader-main">
        {/* A click in the pages closes the window open under the bar; a selection made
            there opens the menu of the passage. */}
        <div
          ref={pages}
          className="reader-body"
          onMouseDown={() => setMenu(undefined)}
          onMouseUp={select}
          onKeyUp={(event) => {
            if (event.shiftKey) select()
          }}
          onScrollCapture={() => setSelected(undefined)}
        >
          {file &&
            (pdf ? (
              <Suspense fallback={<p className="hint">Chargement du lecteur…</p>}>
                <PdfPages
                  key={file.id}
                  url={`/api/resources/${file.id}/file`}
                  zoom={zoom}
                  target={target}
                  onPage={setCurrent}
                  onText={onText}
                  after={after}
                />
              </Suspense>
            ) : (
              <TextPages
                key={file.id}
                resourceId={file.id}
                zoom={zoom}
                target={target}
                onPage={setCurrent}
                onText={onText}
                after={after}
              />
            ))}
          {selected && (
            <div
              role="menu"
              aria-label="Actions sur le passage"
              className="passage-menu"
              style={{ left: selected.x, top: selected.y }}
              onMouseDown={(event) => event.preventDefault()} // the selection stays
              onMouseUp={(event) => event.stopPropagation()}
            >
              {assistant && (
                <button type="button" role="menuitem" onClick={() => void explain()}>
                  <Icon name="chat" size={16} />
                  Expliquer
                </button>
              )}
              <button type="button" role="menuitem" onClick={() => void toggleHighlight()}>
                <Icon name="highlight" size={16} />
                {selected.highlighted.length > 0 ? 'Retirer le surlignage' : 'Surligner'}
              </button>
              <button type="button" role="menuitem" onClick={writeQuestion}>
                <Icon name="plus" size={16} />
                Créer une question
              </button>
            </div>
          )}
          {writing && file && (
            <QuestionWriter
              key={`${writing.page}-${writing.x}-${writing.y}`}
              resourceId={file.id}
              page={writing.page}
              passage={writing.passage}
              x={writing.x}
              y={writing.y}
              link={link}
              onClose={() => setWriting(undefined)}
            />
          )}
        </div>
        {assistant && panel && file && (
          <AssistantPanel
            resourceId={file.id}
            page={current}
            conversation={conversation}
            link={link}
            onChange={setConversation}
            onGo={go}
            onClose={() => setPanel(false)}
          />
        )}
      </div>
    </div>
  )
}

type OutlineProps = {
  title: string
  headings: Heading[]
  here: Heading | undefined // the section being read
  onGo: (page: number) => void
}

/** The outline of the file: its first titles, each one unfolding the titles under it. */
function Outline({ title, headings, here, onGo }: OutlineProps) {
  const top = Math.min(...headings.map((heading) => heading.level))
  const groups: { heading: Heading; children: Heading[] }[] = []
  for (const heading of headings) {
    if (heading.level === top || groups.length === 0) groups.push({ heading, children: [] })
    else groups[groups.length - 1].children.push(heading)
  }
  // The group of the section being read starts unfolded.
  const [open, setOpen] = useState<ReadonlySet<number>>(
    () =>
      new Set(
        groups
          .map((group, k) =>
            group.heading === here || (here && group.children.includes(here)) ? k : -1,
          )
          .filter((k) => k >= 0),
      ),
  )

  function toggle(k: number) {
    const next = new Set(open)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    setOpen(next)
  }

  return (
    <div role="dialog" aria-label="Sommaire" className="reader-menu">
      <div className="label reader-menu-title">Sommaire · {title}</div>
      {headings.length === 0 && (
        <p className="hint reader-menu-empty">
          Ce document n'a pas de sommaire : avance page par page.
        </p>
      )}
      {groups.map((group, k) => (
        <Fragment key={k}>
          <OutlineRow
            heading={group.heading}
            top
            here={here}
            open={group.children.length > 0 ? open.has(k) : undefined}
            onToggle={() => toggle(k)}
            onGo={onGo}
          />
          {open.has(k) &&
            group.children.map((child, j) => (
              <OutlineRow key={j} heading={child} here={here} onGo={onGo} />
            ))}
        </Fragment>
      ))}
    </div>
  )
}

type RowProps = {
  heading: Heading
  top?: boolean
  here: Heading | undefined
  open?: boolean // undefined: nothing under it to unfold
  onToggle?: () => void
  onGo: (page: number) => void
}

function OutlineRow({ heading, top = false, here, open, onToggle, onGo }: RowProps) {
  const classes = ['outline-row', top ? 'top' : 'child', heading === here ? 'current' : '']
  return (
    <div className={classes.join(' ').trim()}>
      <span>
        {open !== undefined && (
          <button
            type="button"
            className="outline-toggle"
            aria-label={`${open ? 'Replier' : 'Déplier'} ${heading.title}`}
            aria-expanded={open}
            onClick={onToggle}
          >
            <Icon name="next" size={16} />
          </button>
        )}
      </span>
      <button type="button" className="outline-title" onClick={() => onGo(heading.page)}>
        {heading.title}
      </button>
      <span className="outline-page">{heading.page}</span>
      <span className="outline-marker" />
    </div>
  )
}

type FilesProps = { subject: Subject; shown: number; onRead: (resourceId: number) => void }

/** The files of the subject: another one is read in a click. */
function Files({ subject, shown, onRead }: FilesProps) {
  return (
    <div role="dialog" aria-label="Documents de la matière" className="reader-menu files">
      <div className="label reader-menu-title">Documents · {subject.name}</div>
      {subject.resources.map((resource) => (
        <button
          key={resource.id}
          type="button"
          className={`file-row${resource.id === shown ? ' current' : ''}`}
          onClick={() => onRead(resource.id)}
        >
          <span className="file-row-text">
            <span className="file-row-name">{resource.file_name}</span>
            <span className="hint">{fileSummary(resource)}</span>
          </span>
          <span className="outline-marker" />
        </button>
      ))}
    </div>
  )
}

/** The page a file opens at: the one asked; else, in free reading, the last one read,
 *  within the pages asked if any (a chapter opens at its start otherwise). */
function openingPage(opening: Opening, lastPage: number | null, free: boolean): number {
  if (opening.page !== undefined) return opening.page
  const [first, last] = opening.within ?? [1, Number.MAX_SAFE_INTEGER]
  if (free && lastPage !== null && first <= lastPage && lastPage <= last) return lastPage
  return first
}
