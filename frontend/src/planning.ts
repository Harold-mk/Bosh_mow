/* How a slot of the planning is named and described (R36), on Planning, and on
   Accueil and the Bilan, which announce the next evening. */

import type { PlannedSlot, Settings } from './api.ts'
import { evaluationTitle, kindTitle, purpose } from './evaluations.ts'
import { count, localDate } from './format.ts'

/** A time of the day, from minutes after midnight: "9:05", "19:30". */
export function clock(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}`
}

/** An hour as a sentence says it: "19 h", "19 h 30". */
export function hour(minutes: number): string {
  const rest = minutes % 60
  return `${Math.floor(minutes / 60)} h${rest ? ` ${String(rest).padStart(2, '0')}` : ''}`
}

/** When the evening of a day starts, which also opens with its evaluations (R36). */
export function eveningStart(settings: Settings, isoDate: string): number {
  const weekend = [0, 6].includes(localDate(isoDate).getDay())
  return weekend ? settings.weekend_start : settings.weekday_start
}

/** What is left of an evening, for a tile: "Statistiques, puis Python data", the
 *  evaluations by their title; "File du jour" when no notion is left. */
export function subjectsOf(slots: PlannedSlot[]): string {
  const names: string[] = []
  for (const slot of slots) {
    if (slot.state !== 'planned' || (slot.kind !== 'notion' && slot.kind !== 'evaluation')) {
      continue
    }
    const name = slotLines(slot)[0]
    if (names[names.length - 1] !== name) names.push(name)
  }
  return names.length ? names.join(', puis ') : 'File du jour'
}

/** An evening in a sentence: "File du jour, puis Statistiques, 4.4 Écart-type, et 1
 *  autre notion." */
export function eveningSentence(slots: PlannedSlot[]): string {
  const notions = slots.filter((slot) => slot.kind === 'notion')
  const parts = slots
    .filter((slot) => slot.kind === 'queue' || slot.kind === 'evaluation' || slot === notions[0])
    .map((slot, k) => {
      if (slot.kind === 'notion') return `${slot.subject}, ${notionLabel(slot)}`
      if (slot.kind === 'queue') return k === 0 ? 'File du jour' : 'la file du jour'
      return slotLines(slot)[0]
    })
  const others =
    notions.length > 1 ? `, et ${count(notions.length - 1, 'autre notion', 'autres notions')}` : ''
  return `${parts.join(', puis ')}${others}.`
}

/** The notion of a slot: "4.4 Écart-type"; of a chapter not cut yet, "Chapitre 5,
 *  Lois usuelles". */
export function notionLabel(slot: PlannedSlot): string {
  if (slot.notion_number !== null) {
    return `${slot.chapter_number}.${slot.notion_number} ${slot.notion_title}`
  }
  if (slot.chapter_number === null) return 'Une notion'
  const title = slot.chapter_title ? `, ${slot.chapter_title}` : ''
  return `Chapitre ${slot.chapter_number}${title}`
}

/** On its block: its title, then a line under it. */
export function slotLines(slot: PlannedSlot): [string, string] {
  if (slot.kind === 'queue') return ['File du jour', 'Questions à réviser']
  if (slot.kind === 'notion') return [slot.subject ?? 'Notion', notionLabel(slot)]
  if (slot.kind === 'evaluation') {
    return [evaluationTitle(named(slot), false), 'Chronométrée, sans le cours']
  }
  return ['Pause', '']
}

/** In the detail of a slot: its kind, its title and what it holds. */
export function slotDetail(slot: PlannedSlot): { kind: string; title: string; what: string } {
  if (slot.kind === 'notion') {
    const label = notionLabel(slot)
    return {
      kind: 'Notion',
      title: slot.subject ? `${slot.subject} · ${label}` : label,
      what:
        slot.notion_id === null && slot.notion_number === null
          ? "Ce chapitre n'est pas encore découpé en notions : il le sera avant que tu l'étudies."
          : `Prétest, lecture guidée, test et exercice sur ${slot.notion_title}.`,
    }
  }
  if (slot.kind === 'evaluation') {
    return {
      kind: kindTitle(named(slot)),
      title: evaluationTitle(named(slot)),
      what: `Chronométrée et sans le cours. ${purpose(named(slot))}`,
    }
  }
  return {
    kind: 'File du jour',
    title: 'File du jour',
    what: 'Les questions dont la date de révision tombe ce jour-là, toutes matières mélangées.',
  }
}

function named(slot: PlannedSlot) {
  return {
    kind: slot.evaluation_kind ?? 'chapter',
    attempt: slot.attempt ?? 1,
    subject: slot.subject ?? '',
    chapter_number: slot.chapter_number,
    chapter_title: slot.chapter_title,
  }
}
