import { type ReactNode, type RefObject, useEffect, useRef } from 'react'

/** Where to scroll: `at` makes each request new, even to the same page. */
export type Target = { page: number; at: number }

/** What the pages of the reader take, whatever the kind of file. */
export type PagesProps = {
  zoom: number // in %
  target: Target
  onPage: (page: number) => void // the page in view, as the reading scrolls
  onText: () => void // the text of a page is shown: its highlights can be drawn
  after?: (page: number) => ReactNode // what comes after a page: the end of a notion
}

/** Scroll to the target once the pages are laid out, and tell which page is in view
 *  (the last one whose top is above the upper part of the view). When the reader gets
 *  wider or narrower, as the assistant opens, the place read stays in view. */
export function usePageScroll(
  box: RefObject<HTMLDivElement | null>,
  target: Target,
  ready: boolean,
  onPage: (page: number) => void,
) {
  const frame = useRef(0)
  // The place read: a page, and how far down it the view starts, in parts of it.
  const place = useRef({ page: target.page, within: 0 })

  useEffect(() => {
    const root = box.current
    if (!root || !ready) return
    const page = root.querySelector<HTMLElement>(`[data-page="${target.page}"]`)
    if (page) root.scrollTop = page.offsetTop - 16
  }, [box, target, ready])

  // A new width lays the pages out anew, once they have taken it: back to the place.
  useEffect(() => {
    const root = box.current
    if (!root || !ready) return
    let width = root.clientWidth
    let restore = 0
    const observer = new ResizeObserver(() => {
      if (root.clientWidth === width) return
      width = root.clientWidth
      cancelAnimationFrame(restore)
      restore = requestAnimationFrame(() => {
        const { page, within } = place.current
        const shown = root.querySelector<HTMLElement>(`[data-page="${page}"]`)
        if (shown) root.scrollTop = shown.offsetTop + within * shown.offsetHeight
      })
    })
    observer.observe(root)
    return () => {
      observer.disconnect()
      cancelAnimationFrame(restore)
    }
  }, [box, ready])

  return () => {
    if (frame.current) return
    frame.current = requestAnimationFrame(() => {
      frame.current = 0
      const root = box.current
      if (!root) return
      const top = root.scrollTop + 80
      let found = 1
      let read: HTMLElement | undefined
      for (const page of root.querySelectorAll<HTMLElement>('[data-page]')) {
        if (page.offsetTop <= root.scrollTop) read = page
        if (page.offsetTop > top) break
        found = Number(page.dataset.page)
      }
      if (read) {
        const within = (root.scrollTop - read.offsetTop) / Math.max(read.offsetHeight, 1)
        place.current = { page: Number(read.dataset.page), within }
      }
      onPage(found)
    })
  }
}
