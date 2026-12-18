import { createContext, useContext, useEffect, useState } from 'react'
import { getFrench } from './api.ts'

/* Claude writes questions, exercises and evaluations in English (R5); the local model
   translates them into French in the background (T9). A screen shows the French of
   each text once it exists, and the English one click away. */

const known = new Map<string, string>() // the French found, by its English

/** How a screen shows texts written in English. */
export type Shown = {
  text: (english: string) => string // the French, unless the original is asked
  lang: (english: string) => 'en' | undefined // 'en' while the English shows
  translated: boolean // a text at least has its French: the original can be asked
  original: boolean // the English is asked
  setOriginal: (original: boolean) => void
  // The French of these texts is being looked for: they wait, a few milliseconds,
  // rather than flash in English.
  waiting: (...texts: (string | null | undefined)[]) => boolean
}

/** The texts as written, in English: outside a screen that looks for their French. */
const AS_WRITTEN: Shown = {
  text: (english) => english,
  lang: () => 'en',
  translated: false,
  original: false,
  setOriginal: () => {},
  waiting: () => false,
}

/** Look for the French of `texts`. In their own words, the texts the student wrote
 *  (T4) have none to look for: `english` false. */
export function useFrench(texts: readonly (string | null | undefined)[], english = true): Shown {
  const [original, setOriginal] = useState(false)
  const [looked, setLooked] = useState<ReadonlySet<string>>(() => new Set())
  const wanted = english ? texts.filter((text): text is string => Boolean(text)) : []
  const key = JSON.stringify(wanted)

  useEffect(() => {
    const missing = (JSON.parse(key) as string[]).filter((text) => !known.has(text))
    if (missing.length === 0) return
    let stopped = false
    const done = () => {
      if (!stopped) setLooked((before) => new Set([...before, ...missing]))
    }
    getFrench(missing).then((found) => {
      for (const [one, french] of Object.entries(found)) known.set(one, french)
      done()
    }, done) // without its French, a text shows in English
    return () => {
      stopped = true
    }
  }, [key])

  const french = (text: string) => (english && !original ? known.get(text) : undefined)
  return {
    text: (text) => french(text) ?? text,
    lang: (text) => (!english || french(text) !== undefined ? undefined : 'en'),
    translated: wanted.some((text) => known.has(text)),
    original,
    setOriginal,
    waiting: (...some) =>
      some.some((text) => text && wanted.includes(text) && !known.has(text) && !looked.has(text)),
  }
}

export const French = createContext<Shown>(AS_WRITTEN)

/** How the screen around shows its texts written in English. */
export function useShown(): Shown {
  return useContext(French)
}

/** « Voir l'original »: the English that Claude wrote, and back to the French. */
export function OriginalToggle({ shown }: { shown: Shown }) {
  if (!shown.translated) return null
  return (
    <button
      type="button"
      className="original-toggle"
      title="Traduit par le modèle local depuis l'anglais de Claude"
      onClick={() => shown.setOriginal(!shown.original)}
    >
      {shown.original ? 'Voir en français' : "Voir l'original"}
    </button>
  )
}
