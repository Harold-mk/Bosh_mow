/* How numbers and dates are written in the interface, in French. */

import type { MasteryView, Resource } from './api.ts'

const DAY = 24 * 60 * 60 * 1000

/** A duration in minutes: "30 min", "1 h", "1 h 30", "7 h 05". */
export function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (hours === 0) return `${minutes} min`
  return rest ? `${hours} h ${String(rest).padStart(2, '0')}` : `${hours} h`
}

/** A time as a key figure: ["45", "min"] under an hour, then hours to a tenth: ["17,4", "h"]. */
export function timeFigure(minutes: number): [string, string] {
  if (minutes < 60) return [String(minutes), 'min']
  return [String(Math.round(minutes / 6) / 10).replace('.', ','), 'h']
}

/** Under a mastery (R29): "3 notions maîtrisées sur 9", and the chapters cut so far
 *  while some are not: ", 2 chapitres découpés sur 6". */
export function masteredLine(mastery: MasteryView): string {
  const mastered = count(mastery.mastered, 'notion maîtrisée', 'notions maîtrisées')
  const notions = `${mastered} sur ${mastery.notions}`
  if (mastery.chapters_cut === mastery.chapters) return notions
  const cut = count(mastery.chapters_cut, 'chapitre découpé', 'chapitres découpés')
  return `${notions}, ${cut} sur ${mastery.chapters}`
}

/** A count and its noun: "0 page", "1 page", "400 pages" (singular below 2, in French). */
export function count(n: number, singular: string, plural = `${singular}s`): string {
  return `${n} ${n < 2 ? singular : plural}`
}

/** A calendar date 'YYYY-MM-DD' as "15 janv.", with the year if it is not this one. */
export function shortDate(isoDate: string): string {
  return formatDate(isoDate, 'short')
}

/** A calendar date 'YYYY-MM-DD' as "15 janvier", with the year if it is not this one. */
export function longDate(isoDate: string): string {
  return formatDate(isoDate, 'long')
}

/** A calendar date 'YYYY-MM-DD' with its day of the week: "samedi 21 novembre", or
 *  "sam. 21 nov." when `short`; with the year if it is not this one. */
export function weekdayDate(isoDate: string, short = false): string {
  const date = localDate(isoDate)
  return new Intl.DateTimeFormat('fr-FR', {
    weekday: short ? 'short' : 'long',
    day: 'numeric',
    month: short ? 'short' : 'long',
    year: date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  }).format(date)
}

/** A day to come: "aujourd'hui", "demain", or "samedi 21 novembre". */
export function dayToCome(isoDate: string): string {
  const days = daysUntil(isoDate)
  if (days <= 0) return "aujourd'hui"
  return days === 1 ? 'demain' : weekdayDate(isoDate)
}

/** The day of the month and the month of a calendar date: ["21", "nov."]. */
export function dayAndMonth(isoDate: string): [string, string] {
  const date = localDate(isoDate)
  const month = new Intl.DateTimeFormat('fr-FR', { month: 'short' }).format(date)
  return [String(date.getDate()), month]
}

/** A day as "Mardi 25 novembre". */
export function dayLabel(moment: Date): string {
  const text = new Intl.DateTimeFormat('fr-FR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(moment)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** Whole days from today to a calendar date 'YYYY-MM-DD'; negative once it is past. */
export function daysUntil(isoDate: string): number {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((localDate(isoDate).getTime() - today.getTime()) / DAY)
}

/** Where a range of pages is: "p. 12–14", "sections 2–3" in a Markdown file; with the
 *  name of the file first when `withFile` ("stats.pdf, p. 12–14"). */
export function pagesOf(
  file: Resource | undefined,
  first: number,
  last: number,
  withFile = false,
): string {
  const range = first === last ? `${first}` : `${first}–${last}`
  const pages =
    file?.kind === 'markdown'
      ? `${first === last ? 'section' : 'sections'} ${range}`
      : `p. ${range}`
  return withFile && file ? `${file.file_name}, ${pages}` : pages
}

/** "PDF · 400 pages" or "Markdown · 6 sections". */
export function fileSummary(resource: Resource): string {
  return resource.kind === 'pdf'
    ? `PDF · ${count(resource.page_count, 'page')}`
    : `Markdown · ${count(resource.page_count, 'section')}`
}

function formatDate(isoDate: string, month: 'short' | 'long'): string {
  const date = localDate(isoDate)
  const year = date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric'
  return new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month, year }).format(date)
}

/** A local date as a calendar date 'YYYY-MM-DD'. */
export function isoDay(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${String(date.getDate()).padStart(2, '0')}`
}

/** The calendar date `days` after another (before, when negative). */
export function addDays(isoDate: string, days: number): string {
  const date = localDate(isoDate)
  date.setDate(date.getDate() + days)
  return isoDay(date)
}

/** Midnight of a calendar date, in local time (new Date('2027-01-15') would be UTC). */
export function localDate(isoDate: string): Date {
  const [year, month, day] = isoDate.split('-').map(Number)
  return new Date(year, month - 1, day)
}
