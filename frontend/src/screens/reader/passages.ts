import type { Highlight as Saved, NewHighlight } from '../../api.ts'

/* A passage of a page is placed by characters of the text of the page as the reader
   shows it: the text layer of a PDF page, the text of a Markdown section. Each such
   text is marked with the class `page-text`, under the element of its page, which
   carries `data-page`. Highlights are drawn with the CSS Custom Highlight API: the
   pages are never changed. */

const NAME = 'reader-highlight'

/** The text of each page in view, by page number. */
function pageTexts(root: ParentNode): Map<number, HTMLElement> {
  const texts = new Map<number, HTMLElement>()
  for (const text of root.querySelectorAll<HTMLElement>('.page-text')) {
    const page = text.closest<HTMLElement>('[data-page]')
    if (page) texts.set(Number(page.dataset.page), text)
  }
  return texts
}

function textNodes(element: Node): Text[] {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  while (walker.nextNode()) nodes.push(walker.currentNode as Text)
  return nodes
}

/** The parts of a selection, page by page: a selection over two pages gives two. */
export function selectedPassages(root: ParentNode, range: Range): NewHighlight[] {
  const passages: NewHighlight[] = []
  for (const [page, element] of pageTexts(root)) {
    if (!range.intersectsNode(element)) continue
    let start = -1
    let stop = -1
    let count = 0
    for (const node of textNodes(element)) {
      const length = node.data.length
      if (range.intersectsNode(node)) {
        const from = node === range.startContainer ? range.startOffset : 0
        const to = node === range.endContainer ? range.endOffset : length
        if (to > from) {
          if (start < 0) start = count + from
          stop = count + to
        }
      }
      count += length
    }
    if (start < 0) continue
    const part = rangeOf(element, start, stop)
    const text = part ? textOf(part) : ''
    if (text) passages.push({ page, start, stop, text })
  }
  return passages
}

// A line of a PDF ends with a <br>; a title, a paragraph or a cell of Markdown is a
// block: either one parts two words that the text alone would join.
const BREAKS = new Set(['BR', 'P', 'LI', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'TR', 'TD', 'TH', 'PRE', 'DIV'])

/** The words of a passage, one space between two, as the student reads them. */
function textOf(range: Range): string {
  const words: string[] = []
  const fragment = range.cloneContents()
  // A formula drawn by KaTeX holds its text twice: its LaTeX source stands for it.
  for (const formula of fragment.querySelectorAll('.katex')) {
    const source = formula.querySelector('annotation')?.textContent
    const shown = formula.querySelector('.katex-html')?.textContent ?? ''
    formula.replaceWith(source ? ` $${source}$ ` : shown)
  }
  const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT)
  while (walker.nextNode()) {
    const node = walker.currentNode
    if (node instanceof Text) words.push(node.data)
    else if (BREAKS.has(node.nodeName)) words.push(' ')
  }
  return words.join('').replace(/\s+/g, ' ').trim()
}

/** The range of the characters [start, stop) of the text of a page. */
function rangeOf(element: HTMLElement, start: number, stop: number): Range | undefined {
  const range = document.createRange()
  let count = 0
  let started = false
  for (const node of textNodes(element)) {
    const length = node.data.length
    if (!started && start <= count + length) {
      range.setStart(node, start - count)
      started = true
    }
    if (started && stop <= count + length) {
      range.setEnd(node, stop - count)
      return range
    }
    count += length
  }
  return undefined // the text is shorter: the file was read otherwise
}

/** The highlights a passage overlaps, on its page. */
export function overlapping(highlights: Saved[], passage: NewHighlight): Saved[] {
  return highlights.filter(
    (one) => one.page === passage.page && one.start < passage.stop && passage.start < one.stop,
  )
}

/** Draw the highlights on the pages in view, in place of those drawn before. */
export function drawHighlights(root: ParentNode, highlights: Saved[]) {
  if (!('highlights' in CSS)) return // too old a WebView2: the passages stay saved
  const texts = pageTexts(root)
  const ranges = highlights.flatMap((one) => {
    const element = texts.get(one.page)
    const range = element && rangeOf(element, one.start, one.stop)
    return range ? [range] : []
  })
  CSS.highlights.set(NAME, new Highlight(...ranges))
}

export function clearHighlights() {
  if ('highlights' in CSS) CSS.highlights.delete(NAME)
}
