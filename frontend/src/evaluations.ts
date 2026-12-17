/* How an evaluation is named and described, on Évaluations and on Accueil. */

import type { UpcomingEvaluation } from './api.ts'
import { count, daysUntil } from './format.ts'

type Named = Pick<
  UpcomingEvaluation,
  'kind' | 'attempt' | 'subject' | 'chapter_number' | 'chapter_title'
>

/** Its kind, in a chip: "Chapitre", "Rattrapage", "Retest J+30"… */
export function kindLabel({ kind, attempt }: Named): string {
  if (kind === 'chapter') return attempt > 1 ? 'Rattrapage' : 'Chapitre'
  if (kind === 'retest') return attempt > 1 ? 'Retest J+90' : 'Retest J+30'
  return { midterm: 'Mi-parcours', final: 'Examen final', retake: 'Rattrapage' }[kind]
}

/** Its kind, in full: "Évaluation de chapitre", "Examen final", "Retest à 90 jours"… */
export function kindTitle({ kind, attempt }: Named): string {
  if (kind === 'chapter') return attempt > 1 ? 'Rattrapage du chapitre' : 'Évaluation de chapitre'
  if (kind === 'retest') return attempt > 1 ? 'Retest à 90 jours' : 'Retest à 30 jours'
  return {
    midterm: 'Examen à mi-parcours',
    final: 'Examen final',
    retake: "Rattrapage de l'examen final",
  }[kind]
}

/** "Statistiques · chapitre 3, Variables aléatoires", or without the title of the
 *  chapter: "Statistiques · chapitre 3". */
export function evaluationTitle(evaluation: Named, withChapterTitle = true): string {
  const { kind, chapter_number, chapter_title } = evaluation
  const what =
    kind === 'chapter'
      ? `chapitre ${chapter_number}${withChapterTitle ? `, ${chapter_title}` : ''}`
      : {
          midterm: 'examen à mi-parcours',
          final: 'examen final',
          retake: "rattrapage de l'examen final",
          retest: 'retest',
        }[kind]
  return `${evaluation.subject} · ${what}`
}

/** Its questions: "8 questions dont un problème", "20 questions et une épreuve
 *  pratique". A chapter's solo problem is one of its questions. */
export function contentLabel({ kind, questions, practical }: UpcomingEvaluation): string {
  if (!practical) return count(questions, 'question')
  if (kind === 'chapter') return `${count(questions + 1, 'question')} dont un problème`
  return `${count(questions, 'question')} et une épreuve pratique`
}

/** What it is for, in a sentence. */
export function purpose({ kind, attempt }: Named): string {
  if (kind === 'chapter') {
    return attempt > 1
      ? 'Sur les notions ratées, avec des questions nouvelles. Elle valide le chapitre à 80 %.'
      : 'Elle valide le chapitre quand ta maîtrise atteint 80 %.'
  }
  return {
    midterm: "Sur les chapitres étudiés jusqu'ici.",
    final: 'Sur toute la matière étudiée, une semaine avant ton examen.',
    retake: 'Centrée sur les objectifs pas encore acquis.',
    retest: 'Pour vérifier ce que tu as retenu.',
  }[kind]
}

/** Whether it can be taken now: started, or composed and on its day. */
export function isOpen(evaluation: UpcomingEvaluation): boolean {
  return evaluation.started || (evaluation.ready && daysUntil(evaluation.day) <= 0)
}

/** The one to take first: the one started, or else the first by its day. */
export function nextEvaluation(
  evaluations: UpcomingEvaluation[],
): UpcomingEvaluation | undefined {
  return evaluations.find((evaluation) => evaluation.started) ?? evaluations[0]
}
