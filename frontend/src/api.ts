/* Typed calls to the local API (backend/bosh_mow/api.py). A failed call throws an
   Error whose message can be shown as it is: the server explains in French what went
   wrong. */

export type Settings = {
  weekday_minutes: number
  weekend_minutes: number
  plan_if: string
  plan_then: string
  sidebar_collapsed: boolean
  weekday_start: number // the hour each evening starts, in minutes after midnight (R36)
  weekend_start: number
  reminder: boolean // a Windows notification at the hour of the plan (R25)
  translate: boolean // questions shown in French, translated by the local model (T9)
  fullscreen: boolean // a study session in full screen (R16)
  sound: boolean // a sound at the end of the clocks of a session
}

export type Role = 'core' | 'secondary'

/** The pages of one imported file that a chapter covers. */
export type ChapterSource = { resource_id: number; first_page: number; last_page: number }

/** A chapter; `objectives` are positions (from 1) in the objectives of its subject. */
export type Chapter = {
  title: string
  role: Role
  sources: ChapterSource[]
  objectives: number[]
}

/** An imported file. For a Markdown file, a page is a section. */
export type Resource = {
  id: number
  file_name: string
  kind: 'pdf' | 'markdown'
  page_count: number
  read_at: string | null // the last free reading (R37)
}

export type Subject = {
  id: number
  name: string
  exam_date: string // YYYY-MM-DD
  status: 'draft' | 'active' | 'archived'
  objectives: string[]
  chapters: Chapter[]
  resources: Resource[]
  glossary: string[]
}

/** One line of Mes matières. */
export type SubjectSummary = {
  id: number
  name: string
  exam_date: string // YYYY-MM-DD
  chapter_count: number
  resource_count: number
}

/** Objectives, chapters and glossary, as the student reviews and validates them. */
export type Proposal = { objectives: string[]; chapters: Chapter[]; glossary: string[] }

/** For one PDF file: its pages mostly in images, and how many are described (T11). */
export type DescriptionCount = { resource_id: number; to_describe: number; described: number }

/** Where the proposal of Claude for a subject stands. */
export type ProposalState = {
  status: 'pending' | 'running' | 'done' | 'failed'
  error: string | null // why Claude is awaited, or why the proposal failed
  proposal: Proposal | null // once done
}

/** Where the day stands, for the home screen and the sidebar. */
export type Today = {
  due: number // the questions of today's queue: never a backlog (R12, R27)
  due_minutes: number // about how long it takes: an exercise counts 3 minutes
  successful_days: number // R26
  minimum_done: boolean
  missed_yesterday: boolean // warn before a second missed day in a row
  after_absence: boolean // today, the minimum session alone (R27)
  minutes: number // studied today
}

export function getToday(): Promise<Today> {
  return request('GET', '/today')
}

/** How sure the student is of an answer, given before validating it (R6). */
export type Confidence = 'sure' | 'hesitant' | 'guess'

/** An option as it is asked; its number in the question goes back with the answer. */
export type OptionToAsk = { number: number; text: string }

/** A question as it is asked: without its correction, its options in a random order. */
export type QuestionToAsk = {
  id: number
  role: 'pretest' | 'review'
  format: 'mcq' | 'value' | 'short' | 'open' // the open answer is graded by Claude (T6)
  statement: string // in English (R5), or in the student's words (T4)
  options: OptionToAsk[] // an MCQ only
  tolerance: number | null // a value only: relative, 0.01 for 1 %
  subject: string
  resource_id: number // where its answer is (R4)
  first_page: number
  last_page: number
  exercise: ExerciseView | null // an exercise (T3), asked without confidence
  written: boolean // by the student (T4)
}

/** An example worked step by step, to read before a solo problem (R14). */
export type WorkedExample = { statement: string; steps: string[] }

/** What an exercise shows before its answer (T3). */
export type ExerciseView = {
  kind: 'worked' | 'completion' | 'solo'
  topic: string // what the exercises of its notion practise, in English
  given: string[] // all the steps of a worked example, the first of a completion
  to_do: number // the steps left to the student
  worked_example: WorkedExample | null // in a review, while it is offered (R14)
}

/** The correction of an answer, given at once and without AI (T5). */
export type Correction = {
  correct: boolean
  priority: boolean // a mistake made while sure (R10)
  correct_option: number | null // an MCQ: the right option
  explanations: string[] // an MCQ: of each option, by number from 1, in French
  expected: string | null // a value, a short or an open answer: what was expected
  explanation: string | null // a value or a short answer: how to find it, in French
  answer_id: number // the answer saved, which "Je pense avoir juste" refers to
  solution: string[] // an exercise: every step of its solution
}

/** "Je pense avoir juste" (T5): Claude judges a value or a short answer again. */
export type ClaimState = {
  id: number
  answer_id: number
  status: 'pending' | 'accepted' | 'refused' | 'failed'
  comment: string | null // Claude's reason, in French
  detail: string | null // why it failed
}

/** A criterion of an open answer, met or not, with Claude's sentence about it (T6). */
export type CriterionResult = { criterion: string; met: boolean; comment: string }

/** Where the grading of an open answer by Claude stands (T6). */
export type GradingState = {
  id: number
  question_id: number
  status: 'pending' | 'done' | 'failed'
  correct: boolean | null // once done: every criterion met
  provisional: boolean // by the local model, until Claude checks it (D6)
  priority: boolean // a mistake made while sure (R10)
  criteria: CriterionResult[] // once done
  comment: string | null // once done, in French
  expected_answer: string // the model answer, in English
  detail: string | null // why it failed
  solution: string[] // an exercise: every step of its solution
  points: number | null // an exercise, once graded: the points earned…
  out_of: number | null // … out of those of its steps to do
  dropped_at: number | null // an exercise: its first step to do missed, from 1
}

/** A thought put aside during a session, to plan or drop before its end (R17). */
export type Thought = { id: number; text: string }

/** The next notion to study, in the subject with the closest exam. */
export type NotionToStudy = {
  id: number
  title: string
  summary: string
  subject: string
  chapter: string
  resource_id: number
  first_page: number
  last_page: number
}

/** Start the daily queue: the session, and how many questions it has. */
export function startQueue(): Promise<{ id: number; planned: number }> {
  return request('POST', '/sessions')
}

/** The next question of the daily queue; null once it is empty. */
export function nextQuestion(sessionId: number): Promise<QuestionToAsk | null> {
  return request('GET', `/sessions/${sessionId}/next`)
}

/** Answer a question: an MCQ with `chosen_option`, a value or a short answer with
 *  `answer_text`; neither is "Je ne sais pas", without confidence. Without a session
 *  (null), at the end of a notion in free reading, it counts as a review (R37). */
export function giveAnswer(
  sessionId: number | null,
  answer: {
    question_id: number
    chosen_option: number | null
    answer_text: string | null
    confidence: Confidence | null
    seconds: number
  },
): Promise<Correction> {
  return request('POST', sessionId === null ? '/answers' : `/sessions/${sessionId}/answers`, answer)
}

/** Send an open answer to Claude at once (T6): the grading runs while the confidence
 *  is chosen. */
export function sendOpenAnswer(
  sessionId: number,
  answer: {
    question_id: number
    answer_text: string
    seconds?: number // an exercise: its answer is given as it is sent, no confidence
  },
): Promise<{ id: number }> {
  return request('POST', `/sessions/${sessionId}/gradings`, answer)
}

/** The confidence in an open answer already sent (R6): it counts once graded. */
export function giveConfidence(
  gradingId: number,
  given: { confidence: Confidence; seconds: number },
): Promise<GradingState> {
  return request('POST', `/gradings/${gradingId}/confidence`, given)
}

export function getGrading(gradingId: number): Promise<GradingState> {
  return request('GET', `/gradings/${gradingId}`)
}

/** Je pense avoir juste: Claude judges the answer again, in the background. */
export function claimAnswer(answerId: number): Promise<{ id: number }> {
  return request('POST', `/answers/${answerId}/claim`)
}

export function getClaim(claimId: number): Promise<ClaimState> {
  return request('GET', `/claims/${claimId}`)
}

/** End a session, once its thoughts are sorted (R17): whether the day is successful. */
export function endSession(
  sessionId: number,
  completed: boolean,
): Promise<{ minimum_done: boolean }> {
  return request('POST', `/sessions/${sessionId}/end`, { completed })
}

/** Put a thought aside without leaving the question (key P, R17). */
export function noteThought(sessionId: number, text: string): Promise<Thought> {
  return request('POST', `/sessions/${sessionId}/thoughts`, { text })
}

/** The thoughts of a session still to plan or drop. */
export function getThoughts(sessionId: number): Promise<Thought[]> {
  return request('GET', `/sessions/${sessionId}/thoughts`)
}

/** Plan a thought at a local date and time 'YYYY-MM-DDTHH:MM', or drop it (null). */
export function decideThought(thoughtId: number, plannedFor: string | null): Promise<void> {
  return request('POST', `/thoughts/${thoughtId}/decision`, { planned_for: plannedFor })
}

/** J'ai décroché: counted, and the session goes on (R18). */
export function noteWandering(sessionId: number, questionId: number | null): Promise<void> {
  return request('POST', `/sessions/${sessionId}/wanderings`, { question_id: questionId })
}

/** The next notion to study; null if no validated notion has its questions yet. */
export function getNextNotion(): Promise<NotionToStudy | null> {
  return request('GET', '/notions/next')
}

export function getNotion(notionId: number): Promise<NotionToStudy> {
  return request('GET', `/notions/${notionId}`)
}

/** A page of a notion, as it is read: with what it shows if mostly in images (T11). */
export type PageText = { number: number; text: string; description: string | null }

export function getNotionPages(notionId: number): Promise<PageText[]> {
  return request('GET', `/notions/${notionId}/pages`)
}

/** The study of a notion once started (R13), with its session. */
export type NotionSession = {
  session_id: number
  notion: NotionToStudy
  warmup: QuestionToAsk | null // a question already succeeded, first (R15)
  pretests: QuestionToAsk[] // before the reading, not scheduled
  tests: QuestionToAsk[] // after the reading: they enter the reviews
  exercises: QuestionToAsk[] // then: worked example, completion, solo problem (R14)
}

export function startNotion(notionId: number): Promise<NotionSession> {
  return request('POST', `/notions/${notionId}/session`)
}

export function getSettings(): Promise<Settings | null> {
  return request('GET', '/settings')
}

/** The app, for À propos. */
export function getHealth(): Promise<{ status: string; version: string }> {
  return request('GET', '/health')
}

/** Claude as its last call in the log of the AI calls tells: no call is spent. */
export type ClaudeState = {
  installed: boolean // Claude Code is found on this computer
  last_call: string | null // UTC; null: never asked yet
  answered: boolean | null // whether it answered then
  detail: string // why it did not
}

/** The AIs as they are (Paramètres). */
export type AIState = {
  local: 'ready' | 'missing' | 'off' // missing: Ollama runs without the model
  claude: ClaudeState
  waiting_for_claude: number // the tasks not done yet, for Claude…
  translations_waiting: number // … and for the local model (T9)
}

export function getAI(): Promise<AIState> {
  return request('GET', '/ai')
}

/** The data folder, and when the database was last copied, in local time. */
export type DataState = { folder: string; last_backup: string | null }

export function getData(): Promise<DataState> {
  return request('GET', '/data')
}

/** « Sauvegarder maintenant »: a copy of the database, the last ten kept. */
export function backUp(): Promise<DataState> {
  return request('POST', '/data/backup')
}

/** The French of texts written in English by Claude, those already translated by the
 *  local model (T9), by their English; none while translation is off. */
export function getFrench(texts: string[]): Promise<Record<string, string>> {
  return request('POST', '/french', { texts })
}

export function saveSettings(settings: Settings): Promise<Settings> {
  return request('PUT', '/settings', settings)
}

export function listSubjects(): Promise<SubjectSummary[]> {
  return request('GET', '/subjects')
}

export function getSubject(subjectId: number): Promise<Subject> {
  return request('GET', `/subjects/${subjectId}`)
}

/** Start a subject as a draft, hidden until it is validated. */
export function createSubject(name: string, examDate: string): Promise<Subject> {
  return request('POST', '/subjects', { name, exam_date: examDate })
}

/** The subject left being created, to take it up again; null if there is none. */
export function getDraft(): Promise<Subject | null> {
  return request('GET', '/draft')
}

/** Change the name or the exam date of a subject still being created. */
export function updateDraft(subjectId: number, name: string, examDate: string): Promise<Subject> {
  return request('PUT', `/subjects/${subjectId}`, { name, exam_date: examDate })
}

/** Move the exam date of a subject: its final exam and its mid-term follow (R20). */
export function changeExamDate(subjectId: number, examDate: string): Promise<Subject> {
  return request('PUT', `/subjects/${subjectId}/exam-date`, { exam_date: examDate })
}

export function addFile(subjectId: number, file: File): Promise<Resource> {
  const form = new FormData()
  form.append('file', file)
  return request('POST', `/subjects/${subjectId}/files`, form)
}

export function deleteFile(subjectId: number, fileId: number): Promise<void> {
  return request('DELETE', `/subjects/${subjectId}/files/${fileId}`)
}

/** Ask Claude for objectives and chapters, in the background (T1). */
export function askProposal(subjectId: number): Promise<ProposalState> {
  return request('POST', `/subjects/${subjectId}/proposal`)
}

/** Where the proposal stands; null if none was asked for. */
export function getProposal(subjectId: number): Promise<ProposalState | null> {
  return request('GET', `/subjects/${subjectId}/proposal`)
}

/** Save the objectives and chapters as corrected by the student (R2, R3). */
export function validateSubject(subjectId: number, proposal: Proposal): Promise<Subject> {
  return request('POST', `/subjects/${subjectId}/validate`, proposal)
}

/** How far the description of the pages mostly in images is, file by file. */
export function getDescriptions(subjectId: number): Promise<DescriptionCount[]> {
  return request('GET', `/subjects/${subjectId}/descriptions`)
}

/** An imported file with its subject, for the reader. */
export type ResourceView = {
  id: number
  subject_id: number
  file_name: string
  kind: 'pdf' | 'markdown'
  page_count: number // pages of a PDF, sections of a Markdown file
  last_page: number | null // where free reading left it (R37)
}

/** A title of the outline of a file; `page` is a PDF page or a Markdown section. */
export type Heading = { level: number; title: string; page: number }

export function getResource(resourceId: number): Promise<ResourceView> {
  return request('GET', `/resources/${resourceId}`)
}

/** A passage highlighted on a page, placed in characters of the text of the page as
 *  the reader shows it (R37). */
export type Highlight = { id: number; page: number; start: number; stop: number; text: string }
export type NewHighlight = Omit<Highlight, 'id'>

export function getHighlights(resourceId: number): Promise<Highlight[]> {
  return request('GET', `/resources/${resourceId}/highlights`)
}

export function addHighlight(resourceId: number, passage: NewHighlight): Promise<Highlight> {
  return request('POST', `/resources/${resourceId}/highlights`, passage)
}

export function removeHighlight(highlightId: number): Promise<void> {
  return request('DELETE', `/highlights/${highlightId}`)
}

/** The page being read: free reading opens the file there again (R37). */
export function savePosition(resourceId: number, page: number): Promise<void> {
  return request('PUT', `/resources/${resourceId}/position`, { page })
}

/** A free reading: its time counts in the statistics, never for the day (R26, R37). */
export function startReading(resourceId: number): Promise<{ id: number }> {
  return request('POST', '/readings', { resource_id: resourceId })
}

export function countReading(readingId: number, seconds: number): Promise<void> {
  return request('PUT', `/readings/${readingId}`, { seconds })
}

/** The end of a notion already studied, in free reading: some of its questions, to
 *  test oneself if one wants (R37). */
export type NotionEnd = {
  notion_id: number
  title: string
  last_page: number // of its file: the questions come after this page
  questions: number // 2 or 3
}

export function getNotionEnds(resourceId: number): Promise<NotionEnd[]> {
  return request('GET', `/resources/${resourceId}/notion-ends`)
}

/** The closed questions at the end of a notion, graded at once without AI (T5). */
export function getEndQuestions(notionId: number): Promise<QuestionToAsk[]> {
  return request('GET', `/notions/${notionId}/end-questions`)
}

export function getOutline(resourceId: number): Promise<Heading[]> {
  return request('GET', `/resources/${resourceId}/outline`)
}

/** Every page of a file as text: the reader shows a Markdown file so. */
export function getResourcePages(resourceId: number): Promise<PageText[]> {
  return request('GET', `/resources/${resourceId}/pages`)
}

/** Where a background task of Claude stands, and why it waits or failed. */
export type TaskState = {
  status: 'pending' | 'running' | 'done' | 'failed'
  error: string | null
}

/** A chapter in the list of its subject, with where its notions stand. */
export type ChapterSummary = {
  number: number
  title: string
  role: Role
  notions: number // validated
  studied: number
  preparation: TaskState['status'] | null // the proposal of its notions, until validated
}

/** A notion as Claude proposes it, before its title is checked (R3). */
export type ProposedNotion = {
  title: string
  summary: string
  resource_id: number
  first_page: number
  last_page: number
}

/** Where the proposal of the notions of a chapter stands (T1 pass 2). */
export type PreparationState = TaskState & {
  notions: ProposedNotion[] // once done
  boundary_alert: string | null // if the chapter seems to start or end at the wrong place
}

export type QuestionSummary = {
  id: number
  role: 'pretest' | 'review'
  format: 'mcq' | 'value' | 'short' | 'open'
  statement: string // in English (R5), or in the student's words (T4)
  reported: boolean // "Signaler": out of the reviews
  written: boolean // by the student (T4)
  due: boolean // in the daily queue now
}

/** An exercise of a notion (T3, R14): an example worked step by step, a problem to
 *  complete, or a problem to solve alone. */
export type ExerciseSummary = {
  id: number
  kind: 'worked' | 'completion' | 'solo'
  format: 'value' | 'open' // its result: a number, or a reasoning or code
  statement: string // in English (R5)
  reported: boolean // "Signaler": out of the reviews
}

/** Where the writing of the exercises of a notion stands (T3). */
export type ExercisesState = TaskState & {
  none_reason: string | null // done without exercises: why, in English
}

/** A validated notion, with its questions and exercises, and where their writing
 *  stands (T2, T3). */
export type Notion = {
  id: number
  number: number
  title: string
  summary: string
  resource_id: number
  first_page: number
  last_page: number
  studied: boolean
  questions: QuestionSummary[] // [] while Claude writes them
  writing: TaskState | null // null if never asked, as for the first proposals
  exercises: ExerciseSummary[] // [] while Claude writes them, or if none
  exercise_writing: ExercisesState | null // null if never asked
}

export type ChapterView = {
  id: number
  number: number
  title: string
  role: Role
  notions: Notion[] // [] until they are validated
}

export function listChapters(subjectId: number): Promise<ChapterSummary[]> {
  return request('GET', `/subjects/${subjectId}/chapters`)
}

export function getChapter(subjectId: number, number: number): Promise<ChapterView> {
  return request('GET', `/subjects/${subjectId}/chapters/${number}`)
}

/** Where the proposal of the notions of a chapter stands; null if never asked. */
export function getPreparation(subjectId: number, number: number): Promise<PreparationState | null> {
  return request('GET', `/subjects/${subjectId}/chapters/${number}/preparation`)
}

/** Préparer ce chapitre: ask Claude for its notions, or try again at once. */
export function askPreparation(subjectId: number, number: number): Promise<PreparationState> {
  return request('POST', `/subjects/${subjectId}/chapters/${number}/preparation`)
}

/** Save the notions proposed, with their titles as checked (R3): Claude then writes
 *  the questions of each one. */
export function validateNotions(
  subjectId: number,
  number: number,
  titles: string[],
): Promise<ChapterView> {
  return request('POST', `/subjects/${subjectId}/chapters/${number}/notions`, { titles })
}

/** Ask Claude again for the questions of a notion, after a failure. */
export function askQuestions(notionId: number): Promise<TaskState> {
  return request('POST', `/notions/${notionId}/questions`)
}

/** Ask Claude again for the exercises of a notion, after a failure (T3). */
export function askExercises(notionId: number): Promise<ExercisesState> {
  return request('POST', `/notions/${notionId}/exercises`)
}

/** Signaler: take a wrong question out of the reviews. */
export function reportQuestion(questionId: number): Promise<void> {
  return request('POST', `/questions/${questionId}/report`)
}

/** What Claude proposes for a question written by the student (T4). */
export type QuestionProposal = {
  notion_id: number
  notion_title: string
  type: 'concept' | 'calculation' | 'code'
  level: 'recall' | 'explain' | 'apply' | 'analyze'
  difficulty: number // 1 to 3
  first_page: number
  last_page: number
  expected_answer: string
  criteria: string[]
  frequent_errors: string[]
  reformulation: string | null // a clearer question: the student chooses
  out_of_course: boolean // the answer is not in the document
}

/** A question written by the student (T4), from a passage or from the Chapitre page:
 *  Claude completes it, then the student reviews it before it enters the reviews. */
export type UserQuestion = {
  id: number
  chapter_id: number
  chapter_number: number
  statement: string // as written, in its language
  resource_id: number | null // the file of its passage
  page: number | null // the page of its passage; null from the Chapitre page
  passage: string | null
  status: 'waiting' | 'ready' | 'failed' | 'added'
  detail: string | null // why it waits for Claude, or why it failed
  proposal: QuestionProposal | null // once Claude has completed it
  question_id: number | null // once added to the reviews
}

/** A question as the student adds it to the reviews, after reading Claude's
 *  completion, or written alone while Claude is away. */
export type Reviewed = Omit<
  QuestionProposal,
  'notion_title' | 'reformulation' | 'out_of_course'
> & { statement: string }

export function writeOnPassage(
  resourceId: number,
  written: { statement: string; page: number; passage: string },
): Promise<UserQuestion> {
  return request('POST', `/resources/${resourceId}/user-questions`, written)
}

export function writeOnChapter(
  subjectId: number,
  number: number,
  statement: string,
): Promise<UserQuestion> {
  return request('POST', `/subjects/${subjectId}/chapters/${number}/user-questions`, { statement })
}

/** The questions written by the student on a chapter, the last one first. */
export function getUserQuestions(subjectId: number, number: number): Promise<UserQuestion[]> {
  return request('GET', `/subjects/${subjectId}/chapters/${number}/user-questions`)
}

export function addUserQuestion(id: number, reviewed: Reviewed): Promise<UserQuestion> {
  return request('POST', `/user-questions/${id}/add`, reviewed)
}

/** Ask Claude again: at once if the question waits for it, anew if it failed. */
export function retryUserQuestion(id: number): Promise<void> {
  return request('POST', `/user-questions/${id}/retry`)
}

export function removeUserQuestion(id: number): Promise<void> {
  return request('DELETE', `/user-questions/${id}`)
}

/** What the assistant of the reader is asked (T10): a quick action, or the student's
 *  own question (free). */
export type AssistantAction =
  | 'explain'
  | 'why'
  | 'example'
  | 'step_by_step'
  | 'code'
  | 'develop'
  | 'free'

/** The grading of the answer to a question of verification, like an open answer. */
export type VerificationGrading = {
  status: 'pending' | 'done' | 'failed'
  criteria: CriterionResult[] // once done
  comment: string | null
  correct: boolean | null
  provisional: boolean // by the local model (D6)
  detail: string | null // why it failed
}

/** A request to the assistant and its reply: an explanation, its pages, and one
 *  question of verification (R31-R33). */
export type Exchange = {
  id: number
  action: AssistantAction
  question: string | null // the student's own words, for free
  page: number // read when it was asked: that of the passage, on a passage
  notion_id: number | null // the notion of that page: none, no question to add (R35)
  status: 'pending' | 'done' | 'failed'
  explanation: string | null // once done: Markdown with its formulas (R30)
  pages: number[] // the pages it relies on (R33)
  out_of_book: string | null // what goes beyond the document (R33)
  verification: { statement: string; expected_answer: string; criteria: string[] } | null
  local: boolean // answered by the local model, Claude being away (D6)
  detail: string | null // why it failed
  answer_text: string | null // the student's answer to the verification
  grading: VerificationGrading | null // once answered
  user_question_id: number | null // once added to the queue (R35)
}

/** The assistant on a passage, tied to the notion of its page (R35), or on the
 *  document read, with no passage (R33). */
export type Conversation = {
  id: number
  resource_id: number
  page: number // of the passage, or where the conversation began
  passage: string | null // null: on the document
  notion_id: number | null
  notion_title: string | null
  exchanges: Exchange[] // the oldest first
}

/** Open the assistant on a passage selected, or on the page read with no passage. */
export function openConversation(
  resourceId: number,
  opened: { page: number; passage?: string },
): Promise<Conversation> {
  return request('POST', `/resources/${resourceId}/conversations`, opened)
}

export function getConversation(id: number): Promise<Conversation> {
  return request('GET', `/conversations/${id}`)
}

/** Ask the assistant: it answers at once, Claude or the local model (T10). On the
 *  document, `page` is the page read: the request is tied to it (R35). */
export function askAssistant(
  conversationId: number,
  action: AssistantAction,
  question?: string,
  page?: number,
): Promise<{ id: number }> {
  return request('POST', `/conversations/${conversationId}/exchanges`, {
    action,
    question,
    page,
  })
}

/** Answer the question of verification of an exchange: it is graded at once. */
export function answerVerification(exchangeId: number, answerText: string): Promise<void> {
  return request('POST', `/exchanges/${exchangeId}/verification`, { answer_text: answerText })
}

/** « Ajouter à ma file »: the question of verification, to review in « Créées par
 *  toi » before it enters the reviews (R35). */
export function addExchangeToQueue(exchangeId: number): Promise<UserQuestion> {
  return request('POST', `/exchanges/${exchangeId}/add`)
}

/** What an evaluation is (R19, R20, R24). */
export type EvaluationKind = 'chapter' | 'midterm' | 'final' | 'retake' | 'retest'

/** An evaluation to come, composed by Claude two days before its day (T7). */
export type UpcomingEvaluation = {
  id: number | null // null until its composition is asked
  subject_id: number
  subject: string
  kind: EvaluationKind
  attempt: number // 2 and more: a chapter's retake; 2: the retest at J+90
  chapter_number: number | null // a chapter's own evaluation
  chapter_title: string | null
  day: string // YYYY-MM-DD, never in the past (R27)
  minutes: number
  questions: number // its practical part aside
  practical: boolean // a solo problem, or a case with its data
  ready: boolean // composed: it can be taken from its day
  started: boolean // taken now: its clock runs, even app closed (R21)
}

/** An evaluation handed in, with its mark once Claude has graded it (T8, R23). */
export type PastEvaluation = {
  id: number
  subject_id: number
  subject: string
  kind: EvaluationKind
  attempt: number
  chapter_number: number | null
  chapter_title: string | null
  day: string // YYYY-MM-DD, handed in
  minutes: number
  percent: number | null // null while Claude grades it
  passed: boolean | null // 80 % (R19)
  points_added: number // by its contests accepted
  previous_percent: number | null // a retake: the mark of the evaluation it retakes
  retake: 'planned' | 'done' | null // the retake that follows it (R19, R20)
}

/** A question of an evaluation as it is asked: without its correction (R21). */
export type ExamQuestion = {
  id: number
  number: number // its place in the evaluation, from 1
  format: 'mcq' | 'value' | 'short' | 'open'
  statement: string // in English (R5)
  options: OptionToAsk[] // an MCQ: in an order drawn once for the question
  points: number // its rubric (R22)
  practical: boolean // its solo problem, or the practical test of an exam
  case: string | null // the practical test of an exam: its situation…
  data: string | null // … and its data (R21)
}

/** An answer of the copy, saved as soon as it is given. */
export type ExamAnswer = {
  question_id: number
  chosen_option: number | null // an MCQ, from 1
  text: string | null // the other formats
  confidence: Confidence | null // given or not, it never blocks
}

/** An evaluation before, during and after its taking (R21). */
export type Exam = {
  id: number
  kind: EvaluationKind
  attempt: number
  subject: string
  chapter_number: number | null
  chapter_title: string | null
  day: string // YYYY-MM-DD, the day it can be taken from
  minutes: number
  state: 'composing' | 'ready' | 'started' | 'handed_in' | 'graded'
  count: number // its questions, its practical part included, once composed
  practical: boolean
  points: number // its rubric, once composed
  practical_points: number // those of its practical part; 0 without
  early: boolean // a final composed before all was studied: only that is asked
  seconds_left: number | null // while it is taken
  questions: ExamQuestion[] // while it is taken
  answers: ExamAnswer[] // while it is taken
}

export function getExam(evaluationId: number): Promise<Exam> {
  return request('GET', `/evaluations/${evaluationId}`)
}

/** Start an evaluation: its clock runs from now, even with the app closed. */
export function startExam(evaluationId: number): Promise<Exam> {
  return request('POST', `/evaluations/${evaluationId}/start`)
}

/** Save an answer as it stands; both null leaves the question unanswered. */
export function saveExamAnswer(answer: ExamAnswer): Promise<void> {
  const { question_id, ...given } = answer
  return request('PUT', `/evaluation-questions/${question_id}/answer`, given)
}

/** Hand in the copy: Claude grades it in the background (T8). */
export function handInExam(evaluationId: number): Promise<Exam> {
  return request('POST', `/evaluations/${evaluationId}/hand-in`)
}

/** A score: rounded down, so that 80 % shown is 80 % reached. */
export type ScoreView = { points: number; out_of: number; percent: number }

/** The level of a question (R5): restituer, expliquer, appliquer, analyser. */
export type Level = 'recall' | 'explain' | 'apply' | 'analyze'

/** An objective is acquired from 80 %, in progress from 50 % (R23). */
export type ObjectiveStatus = 'acquired' | 'in_progress' | 'not_acquired'

/** A point re-examined by Claude in a contest (T8). */
export type ContestPoint = {
  point: string // a criterion, a step of the solution, or the answer itself
  worth: number
  met: boolean // after the contest
  response: string // Claude's, in French
}

/** The contest of a question (R22, T8): points are only ever added. */
export type ContestView = {
  status: 'pending' | 'accepted' | 'maintained' | 'failed'
  argument: string
  added: number // the points added
  response: string | null // Claude's answer to the argument, once judged
  points: ContestPoint[]
  detail: string | null // why it failed: it can then be contested again
}

/** An option of an MCQ after the grading, in the order it was shown. */
export type OptionResult = { number: number; text: string; correct: boolean; explanation: string }

/** A question of the copy, corrected. */
export type QuestionResult = {
  id: number
  number: number // its place in the evaluation, from 1
  format: 'mcq' | 'value' | 'short' | 'open'
  statement: string // in English (R5)
  practical: boolean
  case: string | null
  data: string | null
  points: number // contests included
  out_of: number
  confidence: Confidence | null
  priority: boolean // a mistake made while sure (R10)
  chosen_option: number | null
  answer: string | null // the text given; both null: not answered
  options: OptionResult[]
  expected: string | null // a value, a short or an open answer: what was expected
  explanation: string | null
  criteria: CriterionResult[] // an open answer: its criteria; the practical: its steps
  comment: string | null // Claude's, on an open answer
  solution: string[] // the practical part: every step of its solution
  resource_id: number // where its answer is (R4)
  first_page: number
  last_page: number
  can_contest: boolean // without all its points, once, within 7 days
  contest: ContestView | null
}

/** A graded evaluation (R23). */
export type Report = {
  id: number
  kind: EvaluationKind
  attempt: number
  total: ScoreView
  passed: boolean // 80 % (R19)
  summary: string | null // Claude's, 3 sentences at most
  objectives: { text: string; score: ScoreView; status: ObjectiveStatus }[]
  chapters: { number: number; title: string; score: ScoreView }[]
  levels: { level: Level; score: ScoreView }[]
  calibration: { confidence: Confidence; right: number; given: number }[]
  questions: QuestionResult[] // the mistakes made while sure first
  retake_day: string | null // YYYY-MM-DD: the retake that follows it (R19, R20)
  retest_day: string | null // YYYY-MM-DD: a final exam's first retest (R24)
}

/** The result of a copy graded; refused while Claude grades it. */
export function getResult(evaluationId: number): Promise<Report> {
  return request('GET', `/evaluations/${evaluationId}/result`)
}

/** Contester: Claude re-examines the question in the background, point by point. */
export function contestQuestion(questionId: number, text: string): Promise<ContestView> {
  return request('POST', `/evaluation-questions/${questionId}/contest`, { text })
}

/** The evaluations to come, by their day. */
export function listEvaluations(): Promise<UpcomingEvaluation[]> {
  return request('GET', '/evaluations')
}

/** The evaluations handed in, the latest first. */
export function listPastEvaluations(): Promise<PastEvaluation[]> {
  return request('GET', '/evaluations/past')
}

/** The message to show for an error caught from a call. */
/** The statistics: over 4 weeks, or since the first day of study. */
export type Period = 'four_weeks' | 'all'

/** Answers right out of those given; the percent is rounded down. */
export type RateView = { right: number; given: number; percent: number }

/** How much of a subject is mastered (R29): each chapter weighs its pages, and a
 *  chapter not cut into notions yet counts as nothing mastered. */
export type MasteryView = {
  percent: number
  mastered: number // notions mastered
  notions: number // those of the chapters cut so far
  chapters_cut: number
  chapters: number
  reached: boolean // 80 % once every chapter is cut
}

/** The answers right for a confidence (R6), for those given with it. */
export type CalibrationLine = {
  confidence: Confidence
  right: number
  given: number
  percent: number
}

/** The Statistiques page, computed from the history on each request (R28). */
export type Statistics = {
  period: Period
  first_day: string // YYYY-MM-DD
  days: number // in the period, today included
  minutes: number
  successful_days: number // the minimum session done (R26)
  answers: RateView
  subjects: {
    id: number
    name: string
    mastery: MasteryView
    answers: RateView // over the period
    minutes: number // over the period
  }[]
  calibration: CalibrationLine[]
  calibration_sentence: string
  wanderings: number // "J'ai décroché" (R18)
  thoughts: number // put in the parking (R17)
  fragile_hour: number | null // the hour when the mind wandered most often
}

/** A day with study time, or done (R26). */
export type StudyDay = {
  day: string // YYYY-MM-DD
  review: number // minutes of daily queue
  notions: number // minutes of new notions
  reading: number // minutes of free reading (R37)
  successful: boolean
}

/** The key figures of a subject (S9), since its start. */
export type SubjectFigures = {
  mastery: MasteryView
  retention: RateView // right answers to questions asked again after 7 days or more
  minutes: number
  calibration: CalibrationLine[]
}

/** Questions of a session coming back, on a day of the week to come or in weeks. */
export type DueView = { day: string | null; weeks: number | null; count: number; priority: number }

/** The report of a sitting: its daily queue, then the notions studied after it. */
export type SessionReport = {
  minutes: number
  queue_answers: number
  notion_answers: number
  answers: RateView
  notions: {
    id: number
    subject: string
    chapter_number: number
    number: number
    title: string
    test: RateView // its questions answered in the session, its pretests aside
  }[]
  calibration: CalibrationLine[]
  next_reviews: DueView[]
  wanderings: number
  today_minutes: number // toward the minimum of the day
  minimum_done: boolean // the day is successful (R26)
  successful_days: number
}

/** A slot of an evening (R36): its hour, its kind, what it holds, done or missed. */
export type PlannedSlot = {
  start: number // minutes after midnight
  minutes: number
  kind: 'evaluation' | 'queue' | 'notion' | 'pause'
  state: 'planned' | 'done' | 'missed'
  subject: string | null
  chapter_number: number | null
  chapter_title: string | null
  notion_id: number | null // null: its chapter is not cut into notions yet
  notion_number: number | null
  notion_title: string | null
  evaluation_id: number | null // null until its composition is asked
  evaluation_kind: EvaluationKind | null
  attempt: number | null
}

/** An evening: gone, read from the history; to come, computed again on each request. */
export type Evening = { day: string; slots: PlannedSlot[] }

/** The evenings from the first day to the last, YYYY-MM-DD: this week by default. */
export function getPlanning(first?: string, last?: string): Promise<Evening[]> {
  return request('GET', first && last ? `/planning?first=${first}&last=${last}` : '/planning')
}

export function getStatistics(period: Period): Promise<Statistics> {
  return request('GET', `/stats?period=${period}`)
}

export function getStudyDays(): Promise<StudyDay[]> {
  return request('GET', '/stats/days')
}

export function getSubjectFigures(subjectId: number): Promise<SubjectFigures> {
  return request('GET', `/subjects/${subjectId}/figures`)
}

export function getSessionReport(sessionIds: number[]): Promise<SessionReport> {
  const ids = sessionIds.map((id) => `ids=${id}`).join('&')
  return request('GET', `/sessions/report?${ids}`)
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method }
  if (body instanceof FormData) {
    init.body = body
  } else if (body !== undefined) {
    init.body = JSON.stringify(body)
    init.headers = { 'Content-Type': 'application/json' }
  }
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch {
    throw new Error('Le serveur local ne répond pas.')
  }
  if (!response.ok) {
    throw new Error(await reasonOf(response))
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T)
}

/** The reason given by the server, which answers {"detail": "…"} for an error. */
async function reasonOf(response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as { detail?: unknown }
    if (typeof detail === 'string') return detail
  } catch {
    // not JSON: fall through to the generic message
  }
  return `Erreur inattendue du serveur (${response.status}).`
}
