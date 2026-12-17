import { Fragment, lazy, Suspense, useEffect, useRef, useState } from 'react'
import { getResourcePages, messageOf, type PageText } from '../../api.ts'
import { Notice } from '../../components/Notice.tsx'
import { type PagesProps, usePageScroll } from './pageScroll.ts'

// Markdown, its formulas and their fonts: loaded when a Markdown file is opened.
const Markdown = lazy(() => import('../../components/Markdown.tsx'))

/** A Markdown file on a single white sheet, section after section, set out with its
 *  titles, lists, tables, code and formulas. */
export function TextPages({
  resourceId,
  zoom,
  target,
  onPage,
  onText,
  after,
}: PagesProps & { resourceId: number }) {
  const box = useRef<HTMLDivElement>(null)
  const [pages, setPages] = useState<PageText[]>()
  const [shown, setShown] = useState(false)
  const [error, setError] = useState<string>()

  useEffect(() => {
    getResourcePages(resourceId).then(setPages, (reason: unknown) => setError(messageOf(reason)))
  }, [resourceId])

  const onScroll = usePageScroll(box, target, shown, onPage)
  return (
    <div ref={box} className="reader-pages" onScroll={onScroll}>
      {error && <Notice>{error}</Notice>}
      {pages && (
        <Suspense fallback={<p className="hint">Chargement du document…</p>}>
          <article className="text-sheet" style={{ fontSize: (15 * zoom) / 100 }}>
            {pages.map((page) => (
              <Fragment key={page.number}>
                <section data-page={page.number} className="text-section">
                  <Markdown text={page.text} className="page-text" />
                </section>
                {after?.(page.number)}
              </Fragment>
            ))}
          </article>
          <Shown
            onShown={() => {
              setShown(true)
              onText()
            }}
          />
        </Suspense>
      )}
    </div>
  )
}

/** Tells, once, when the sections are on the screen: they can be scrolled to, and
 *  their highlights drawn. */
function Shown({ onShown }: { onShown: () => void }) {
  const told = useRef(false)
  useEffect(() => {
    if (told.current) return
    told.current = true
    onShown()
  })
  return null
}
