import katex from 'katex'
import 'katex/dist/katex.min.css'
import { Marked, type TokenizerAndRendererExtension, type Tokens } from 'marked'
import { useMemo } from 'react'
import './Markdown.css'

/** A formula between $…$ in a line, or between $$…$$ on its own: a $ followed or
 *  preceded by a space, or followed by a digit, is a price, not a formula. */
const MATH: TokenizerAndRendererExtension[] = [
  {
    name: 'displayMath',
    level: 'block',
    start: (source) => source.indexOf('$$'),
    tokenizer(source) {
      const found = /^\$\$([\s\S]+?)\$\$/.exec(source)
      if (found) return { type: 'displayMath', raw: found[0], text: found[1].trim() }
    },
    renderer: (token) => formula(token.text as string, true),
  },
  {
    name: 'inlineMath',
    level: 'inline',
    start: (source) => source.indexOf('$'),
    tokenizer(source) {
      const found = /^\$(?![\s$])([^$\n]+?)(?<!\s)\$(?!\d)/.exec(source)
      if (found) return { type: 'inlineMath', raw: found[0], text: found[1] }
    },
    renderer: (token) => formula(token.text as string, false),
  },
]

function formula(tex: string, display: boolean): string {
  // A formula KaTeX cannot read shows as written, in red, rather than breaking the page.
  return katex.renderToString(tex, { displayMode: display, throwOnError: false })
}

// The text comes from a file of the student or from an AI: its HTML is shown as text,
// a link as its words and its address, an image as its description. Nothing in it is
// run, and nothing takes the window elsewhere.
const markdown = new Marked({
  gfm: true,
  breaks: false,
  extensions: MATH,
  renderer: {
    html: ({ text }: Tokens.HTML | Tokens.Tag) => escape(text),
    link({ tokens, href }: Tokens.Link) {
      const words = this.parser.parseInline(tokens)
      return words === escape(href) ? words : `${words} (${escape(href)})`
    },
    image: ({ text }: Tokens.Image) => `<em>[image : ${escape(text)}]</em>`,
  },
})

function escape(text: string): string {
  return text.replace(/[&<>"']/g, (character) => `&#${character.charCodeAt(0)};`)
}

type Props = { text: string; className?: string }

/** Markdown with its formulas (KaTeX) and its code, as the reader and the assistant
 *  show them (R30). Loaded with them only: KaTeX and its fonts are heavy. */
export default function Markdown({ text, className }: Props) {
  const html = useMemo(() => markdown.parse(text, { async: false }), [text])
  return (
    <div className={`markdown${className ? ` ${className}` : ''}`} dangerouslySetInnerHTML={{ __html: html }} />
  )
}
