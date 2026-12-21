# Bosh mow

A personal, local and free desktop app to learn your courses: import your course PDFs,
answer AI-generated questions, review them with spaced repetition and test yourself with exams.

Everything runs on your computer and the interface is in French. Built with Python (FastAPI,
SQLite), React + TypeScript and pywebview, and packaged as a Windows program with
PyInstaller. Spaced repetition uses
[FSRS](https://github.com/open-spaced-repetition/py-fsrs); the AI features use Claude
(through Claude Code) and a local model with Ollama.

> **Status:** all the parts planned for the first version are ready: setting up a
> subject from its files, studying it with questions written by Claude and reviewed with
> spaced repetition, grading every kind of answer, by the code or by Claude, practising
> with exercises solved step by step, taking timed exams graded by Claude, the
> statistics, the planning, the reader with its assistant, and the settings, with the
> questions translated into French by the local model. Since its first real use, the
> assistant also holds a conversation on the document being read, and the app is built
> as a Windows program, `Bosh mow.exe`, with its icon and its shortcuts.

## What it does today

### Setting up a subject

- **First launch:** three study habits, your study time per day (weekdays and weekends) and
  an "if… then…" plan that anchors your daily session.
- **New subject:** give it a name and an exam date, then drop your books (PDF) and notes
  (Markdown). Each file is read on your computer, without AI: its text, its outline
  (bookmarks, Markdown titles, or titles guessed from their size) and the pages that are
  mostly images.
- **Claude's proposal:** from the outline, or the text, of your files, Claude proposes up to
  5 objectives ("Être capable de…") and a split into chapters that covers every page. You
  correct everything before it is saved: objectives, chapter titles, and which chapters are
  core or secondary. Each answer is checked against the rules of its task, and asked again
  once if it breaks one.
- **Without Claude:** when Claude is unavailable (offline, plan limit), you write your
  objectives yourself; the proposal comes later, when Claude is back.
- **Slides:** once the chapters are validated, Claude describes in text the pages that are
  mostly images or diagrams, in the background, so that the questions to come cover the
  whole course.
- **Your subjects:** the list of subjects, closest exam first, and the page of each subject
  with the days left until the exam, its objectives, chapters and documents.

### Studying

- **Notions and questions:** once the chapters are validated, Claude cuts the first chapter
  into notions, the ideas to learn, each with its pages. You validate them, renaming any
  title, then Claude writes the questions of each notion in the background. The next
  chapter is prepared when you start the last prepared one, or when you ask for it.
  "Signaler" removes a wrong question.
- **The daily review:** the questions due today, mixing your subjects, in a 15-minute
  full-screen session. You say how sure you were of each answer ("Sûr", "Hésitant", "Au
  hasard"): with its grading, this sets the next review date with FSRS. A missed question
  comes back later in the session; what is left after 15 minutes waits for the next day.
- **A new notion:** after the review, the next notion of the subject furthest behind its
  final exam:
  a warm-up question on a notion already learned, two pretest questions, a guided reading
  of its pages (the text is hidden after 10 minutes: you look for the answers from memory),
  a test of its five review questions, the "why?" one last, its exercises, then a 5-minute
  break before the next notion.
- **Focus:** a "Ne pas déranger" check and full screen before each session, a parking for
  passing thoughts (P key) sorted at the end, and "J'ai décroché" when your mind wanders.
- **Home:** the session of the day, the questions due today and your successful days, the
  days when the minimum session was done; the sidebar shows today's minutes toward that
  15-minute minimum. No screen counts missed days or late questions: the app only warns
  before a second missed day in a row, and after an absence it proposes the minimum
  session alone.
- **Reader:** the original pages of your PDFs, with their outline, page navigation and
  zoom, opened from a subject or a chapter. From a correction ("Voir le cours") or the
  guided reading, it opens at the right page over the session, which waits underneath.

### Grading

- **Without AI, at once:** multiple-choice questions, values and short answers are graded by
  the code. A value is right within the tolerance of its question, written with a comma or
  a point, as a fraction, or with its unit. A short answer is compared without case,
  accents or punctuation, with one typo tolerated, except on a digit and in an answer under
  4 characters ("n-1" is not "n-2").
- **Open answers, by Claude:** Entrée sends your answer to Claude, which grades it while you
  choose your confidence: each criterion of the question met or not, with a sentence, then
  a comment and the model answer. The app gives the verdict: right when every criterion is
  met. After 15 seconds of waiting, the session goes on, and the grading shows at the end.
- **"Je pense avoir juste":** a value or a short answer that the code found wrong goes to
  Claude in the background. If Claude agrees, the answer becomes right in the history, the
  question is rescheduled, and your wording is accepted from then on.
- **Without Claude:** a local model, Qwen 3.5 4B with Ollama, grades open answers instead,
  provisionally. Claude checks those gradings when it is back, and corrects the history if
  it disagrees.
- **End of session:** the questions to review, the mistakes made while sure first, and the
  gradings that came after their question was left.

### Exercises

- **Written by Claude:** after the questions of a notion, Claude writes its exercises in
  the background: a worked example, a problem to complete and three problems to solve
  alone, each with a step-by-step solution and points for each step. A notion with
  nothing to practise gets none, with the reason. The chapter page lists them, with
  "Signaler" and "Réessayer".
- **In a new notion:** after the test, an 8-minute "Exercice" step: you read the worked
  example, finish the problem to complete, then solve one problem alone. Only the result
  is answered, without confidence. A value is graded by the code; a reasoning or a piece
  of code is graded by Claude, step by step against the solution (code is read, never
  run). It is right with 80 % of the points and the last step right; otherwise the app
  shows the step where you dropped off. The whole solution follows each answer.
- **In the reviews:** the three problems to solve alone enter spaced repetition, and each
  counts 3 minutes of the daily 15. Until you solve two of a notion in a row, "Revoir
  l'exemple résolu" shows its worked example again.

### Exams

- **Planned for you:** a chapter exam 2 days after its last notion is studied, a mid-term
  halfway to the final, the final exam 7 days before the exam date, and two retests 30 and
  90 days after it. The dates follow the exam date of the subject, which can be changed
  on its page: the final and the mid-term move with it until they are started. Each exam
  is set at the start of the evening of its day. The "Évaluations" page lists those to
  come and those taken, with their mark; the home page shows the next one.
- **Written by Claude:** 2 days before its day, Claude writes the exam in the background:
  questions never seen in a session, on the notions already studied only, with at least
  half of the points on applying and analysing, and every objective asked at least twice.
  A chapter exam lasts 20 minutes, with 8 questions and a problem to solve alone; the
  mid-term 45 minutes, with a short practical case; the final 2 hours, with 20 questions
  and a practical case worth about 40 % of the time; a retest 15 minutes, with 6
  questions. An exam not ready on its day is announced for the next one.
- **Taking it:** full screen and timed, without the course or any correction until the
  end. You move freely between the questions and give your confidence for each answer.
  Each answer is saved at once: if you leave or close the app, the clock goes on and you
  resume where you were; at zero, the copy is handed in as it is.
- **Graded by Claude:** the code grades the closed questions, and Claude alone grades the
  written answers and the steps of the problems (no provisional grading: a mark is given
  once). The result shows the mark against the 80 % threshold, the objectives acquired, in
  progress or not acquired, the score by chapter and by level, how right you were when
  sure, hesitant or guessing, a summary by Claude, then the correction of each question,
  the mistakes made while sure first, with "Voir le cours".
- **What follows:** the questions missed come back in the daily review the next day. A
  chapter under 80 % gets a retake 3 days later, with new questions on the notions missed;
  after the final, a retake 4 days later on the objectives not acquired yet.
- **Contest:** within 7 days, a question without all its points can be contested once, with
  your argument. Claude re-examines it point by point; points can only be added, and a
  retake that is no longer needed is cancelled.

### Statistics

- **Measured by your answers, not by a feeling:** a notion is mastered once each of its
  review questions has been answered right at least once 7 days or more after the
  previous answer. A subject's mastery weighs each chapter by its pages, and a chapter not
  cut into notions yet counts as nothing mastered; 80 % is the threshold.
- **Statistiques page:** over the last 4 weeks or since the start, your study time, your
  successful days, your right answers and your questions; the study time by day, week or
  month, split between reviews and new notions, with its figures in a table; the mastery,
  right answers and time of each subject; how often you are right when sure, hesitant or
  guessing, in a sentence; and when your mind wandered.
- **Home page:** your regularity over the year, your study time of the last 14 days
  against the 15-minute minimum, and the mastery of each subject.
- **Subject page:** its mastery, its retention (right answers to questions asked again 7
  days or more later), the time spent on it and how right you are for each confidence.
- **Session report:** at the end of the daily review, and of the whole sitting once the
  notions that follow it are done: time, questions, right answers, the daily minimum, the
  questions to review, the test of each notion studied, your confidence and when the
  questions come back.

### Planning and reminders

- **Your evenings:** each one starts at its hour (19:00 on weekdays and 10:00 at the
  weekend by default) and lasts your study time of that day. It holds the exams of the
  day, then the daily review (15 minutes), then 30-minute notions with a 5-minute break
  between two, as many as fit whole.
- **Worked back from your exams:** each notion goes to the subject furthest behind, the
  one with the most notions left per day before its final exam; a chapter not cut yet
  counts about one notion per 6 pages.
- **Planning page:** the week as an hourly grid, with what was done, what was missed and
  what is planned; a slot opens its detail, and today's starts the session. The settings
  window changes the hours, the study times and the "if… then…" plan, and the grid
  follows at once. A missed evening is not carried over as a debt: what was planned moves
  to the following days.
- **Home and session report:** a "Ce soir" tile with the hour of the next slot, the
  programme of the evening, and after a session the next one, tomorrow.
- **Reminder:** once switched on, a Windows notification shows your plan at the start of
  each evening, unless the minimum session is already done; a click opens the app. When
  the app is open, it shows the reminder itself.

### Reading and the assistant

- **Free reading:** "Lire le cours" opens the last file read at its last page. The text of
  a PDF can be selected; Markdown notes are shown with their formulas, code and tables.
  The time spent reading shows in the statistics as "Lecture", but never counts toward
  the daily minimum.
- **Highlights:** a passage selected can be highlighted; the highlights are kept by the
  app, and the file itself is never changed.
- **End of a notion:** in free reading, the end of a notion already studied offers
  "Teste-toi": up to 3 of its review questions, closed ones, answered like a review.
- **Your own questions:** "Créer une question" on a passage, or from the chapter page.
  Claude completes it in the background: the notion it belongs to, the expected answer,
  the criteria, a clearer wording if needed, and whether it goes beyond the course. You
  review it in the "Créées par toi" tab, keeping your wording or Claude's, before it
  enters your reviews; without Claude, you complete it yourself. The "À réviser" tab
  lists the questions of the chapter due today.
- **The assistant:** "Expliquer" on a passage opens a panel beside the pages, where Claude
  explains it at once from its page and its notion, with formulas and code, the pages
  it relies on and what goes beyond the book. "Pourquoi ?", "Un exemple", "Pas à pas",
  "Montre en code", "Développe" or your own question follow in the same thread. Each
  reply ends with a question to check you understood, graded like an open answer;
  "Ajouter à ma file" makes it one of your own questions. When Claude is unavailable,
  the local model answers, and says so. The assistant is not offered over the pretest
  and the test of a new notion.
- **A conversation on the document:** the "Assistant" button opens the panel without a
  passage. Each question you ask goes with the page you are reading, and Claude answers
  from it, the notions and the objectives of its chapter; the quick actions then follow
  its last reply. "Nouvelle conversation" starts again from nothing.

### Settings and translation

- **Questions in French:** Claude writes the questions, exercises and exams in English;
  the local model translates them into French in the background, keeping the code, the
  formulas, the numbers and the glossary terms of the subject as they are, and each
  translation is checked before it is kept. They show in French wherever they appear,
  with "Voir l'original" to read the English; one not translated yet stays in English.
  The questions generated earlier are translated too, those due soonest first.
- **Settings page:** the state of each AI without spending a call (the local model as
  Ollama lists it, Claude as its last call tells) and the tasks still waiting; who does
  what; switches for the translation, the full screen of the sessions, the reminder and
  a discreet sound when a clock of a session ends; the hours, kept by the planning; the
  light theme (a dark one comes later); the version.
- **Your data:** the data folder, opened in the file explorer in one click. The database
  is copied once a day when the app starts, and whenever you ask; the last ten copies
  are kept.

## How it works

- One Python app: a local FastAPI server, on 127.0.0.1 only, and a pywebview window that
  shows the React interface.
- Your data stays on your computer, in `%LOCALAPPDATA%\BoshMow`: the SQLite database and
  its backups, an untouched copy of each imported file, and a log of the AI calls.
- Claude is called through `claude -p` with your Claude subscription, never with an API
  key. It runs without any tool, settings or MCP server: it only sees what the app sends.
  Claude's tasks run in the background, one at a time, and wait while Claude is
  unavailable. A call that runs too long is tried once more, then its task is reported
  as failed.
- Translations have their own background queue, on the local model: they never wait for
  Claude, nor delay its tasks. Each English text is translated once and kept, for every
  question that holds it.
- A chapter is prepared in short calls: its notions first, then, once you validate them,
  the questions of each notion and then its exercises, one call each.
- An exam is written in short calls too: one per chapter, with the questions you have
  already seen so that none comes back, then one for the practical case. The app sets how
  many questions each chapter gets, then checks the levels and the objectives covered.
- An open answer is graded in its own thread as soon as it is sent, never behind a
  background task. When Claude cannot answer, the local model grades it through the local
  API of Ollama, with the same prompt and the same checks.
- When a verdict changes after the fact (a claim accepted, a provisional grading
  overruled), the question is rescheduled by replaying all its answers with FSRS.
- The statistics and the planning are computed from the history of your answers and
  sessions each time they are shown: no figure and no plan is stored apart from that
  history.
- The reminder is two scheduled tasks of Windows, created and removed by the app; they
  run the app with `--reminder`, the built program itself or Python without a console
  from the sources, which shows the notification through PowerShell, without any extra
  library.
- Each AI task has a versioned prompt in [`prompts/`](prompts), a Pydantic output schema
  and automatic checks. The tests never call an AI: they use a fake one.
- The reader draws only the PDF pages near the screen, so that a long book stays light,
  and loads the Markdown and formula renderers only when it first needs them.
- The assistant answers in its own thread, like an open answer, with the last exchanges
  of its conversation, on a passage or on the document, never behind a background task;
  each exchange is kept with its page and its notion.
- The built program carries Python, the libraries, the built interface, the prompts and
  the migrations; it finds them where PyInstaller unpacks them, and calls Claude Code
  without opening a console.
- A backup goes through the backup API of SQLite, so that a copy is whole even while
  the app writes.

## Requirements

- Windows 10 or 11 with the Microsoft Edge WebView2 Runtime (preinstalled on Windows 11)
- Python 3.12 or newer and Node.js 22.22 or newer, to run the app from the sources or
  to build it; the built program needs neither.
- [Claude Code](https://claude.com/claude-code), signed in with a Claude subscription, for
  the AI features.
- Optional: [Ollama](https://ollama.com) with the `qwen3.5:4b` model, which translates
  the questions into French, and grades open answers and explains passages when Claude
  is unavailable.

## Getting started

```powershell
# 1. Python environment
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. Build the interface
cd frontend
npm install
npm run build
cd ..

# 3. Launch the app
python -m bosh_mow
```

To open it like any other desktop app, from the Start menu or the taskbar, build it as
a Windows program (below).

## Building the app

The app can be built as a Windows program with [PyInstaller](https://pyinstaller.org),
installed with the dev dependencies:

```powershell
cd frontend ; npm run build ; cd ..
pyinstaller bosh_mow.spec --noconfirm
```

This makes `dist\Bosh mow\`, about 140 MB: `Bosh mow.exe` and the `_internal` folder
beside it, which it needs. The program runs without Python or Node.js, in its own
window and with its own icon in the taskbar; WebView2, Claude Code and Ollama are still
those of the computer. It uses the same data as the app launched from the sources, in
`%LOCALAPPDATA%\BoshMow`; when the reminder is on, the app last opened, the program or
the sources, is the one Windows starts. With no console, the program shows no errors:
to read them, launch the app from the sources.

`.\shortcuts.ps1` then adds "Bosh mow" to the Start menu and the Desktop. Pinned to the
taskbar, the shortcut and the open window share one icon; a build again keeps them
working.

## Development

Run the Vite dev server and the app in two terminals:

```powershell
cd frontend ; npm run dev     # terminal 1: interface with hot reload
python -m bosh_mow --dev      # terminal 2: app window pointing to the Vite server
```

Tests and code style:

```powershell
pytest
ruff check . ; ruff format .
```

## License

[MIT](LICENSE) © Harold Mokam

PDF files are read with [PyMuPDF](https://pymupdf.readthedocs.io), which is licensed
under the GNU AGPL-3.0 (or a commercial license from Artifex). The reader draws PDF pages
with [PDF.js](https://mozilla.github.io/pdf.js/), licensed under the Apache License 2.0.
Markdown is shown with [marked](https://marked.js.org) and formulas with
[KaTeX](https://katex.org), both licensed under the MIT License.
