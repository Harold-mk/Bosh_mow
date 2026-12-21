"""Local HTTP API used by the interface, on 127.0.0.1 only.

Each request gets its own database connection. An error comes back as
{"detail": message}: a ValueError raised by a module means a request that breaks a
rule (400). The messages meant for the student are in French.
"""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse

from bosh_mow import __version__
from bosh_mow.ai import status
from bosh_mow.ai.ollama import MODEL as LOCAL_MODEL
from bosh_mow.ai.status import ClaudeState, claude_state, local_state, waiting_tasks
from bosh_mow.content import translation
from bosh_mow.content.preparation import (
    ExercisesState,
    PreparationState,
    QuestionsState,
    exercises_state,
    preparation_state,
    questions_state,
    request_exercises,
    request_preparation,
    request_questions,
    validate_notions,
)
from bosh_mow.content.repository import (
    get_exercises,
    get_notions,
    get_questions,
    report_question,
)
from bosh_mow.content.translation import french_of
from bosh_mow.content.user_questions import (
    Passage,
    Reviewed,
    UserQuestion,
    add_to_reviews,
    chapter_questions,
    from_chapter,
    from_passage,
    get_user_question,
    remove_user_question,
    retry_completion,
)
from bosh_mow.db.backup import back_up, last_backup
from bosh_mow.db.connection import connect
from bosh_mow.exams import taking
from bosh_mow.exams.contests import contest
from bosh_mow.exams.history import Past, past_evaluations
from bosh_mow.exams.marking import ContestView, Report, contest_of, get_report
from bosh_mow.exams.planning import (
    Upcoming,
    catch_up,
    change_exam_date,
    evaluations_to_come,
)
from bosh_mow.exams.taking import Exam, get_exam, hand_in, start_exam
from bosh_mow.paths import DataFolder
from bosh_mow.reminder import to_schedule
from bosh_mow.settings import Settings, check_settings, get_settings, save_settings
from bosh_mow.stats.activity import Period
from bosh_mow.stats.figures import (
    SessionReport,
    Statistics,
    StudyDay,
    SubjectFigures,
    session_report,
    statistics,
    study_days,
    subject_figures,
)
from bosh_mow.stats.repository import subject_exists
from bosh_mow.study.assistant import (
    Conversation,
    Explainer,
    add_to_queue,
    answer_in_background,
    answer_verification,
    ask_assistant,
    get_conversation,
    grade_verification_in_background,
    open_conversation,
    open_on_document,
)
from bosh_mow.study.claims import ClaimState, claim_state, make_claim
from bosh_mow.study.gradings import (
    Grader,
    GradingState,
    give_confidence,
    grade_in_background,
    grading_state,
    start_grading,
)
from bosh_mow.study.reading import (
    Highlight,
    add_highlight,
    count_reading,
    get_highlights,
    remove_highlight,
    save_position,
    start_reading,
)
from bosh_mow.study.repository import (
    Confidence,
    Thought,
    add_thought,
    add_wandering,
    decide_thought,
    due_questions,
    undecided_thoughts,
)
from bosh_mow.study.sessions import (
    Correction,
    NotionEnd,
    NotionSession,
    NotionToStudy,
    QuestionToAsk,
    Today,
    answer,
    end_questions,
    find_notion,
    finish,
    next_notion,
    next_question,
    notion_ends,
    start_notion,
    start_queue,
    today,
)
from bosh_mow.study.week import EveningView, evenings_between
from bosh_mow.subjects.descriptions import (
    DescriptionCount,
    description_counts,
    request_descriptions,
)
from bosh_mow.subjects.importer import copy_path, import_file, remove_file
from bosh_mow.subjects.proposal import (
    Proposal,
    ProposalState,
    proposal_state,
    request_proposal,
)
from bosh_mow.subjects.repository import (
    Heading,
    PageText,
    Resource,
    Subject,
    SubjectSummary,
    activate_subject,
    chapter_ids,
    create_draft_subject,
    get_document,
    get_draft,
    get_pages,
    get_subject,
    list_subjects,
    update_draft,
)

router = APIRouter(prefix="/api")


def create_app(
    folder: DataFolder,
    grade: Grader | None = None,
    schedule: Callable[[Settings], None] | None = None,
    explain: Explainer | None = None,
    local_models: Callable[[], list[str] | None] | None = None,
) -> FastAPI:
    """The API, working on the data in `folder`; `grade` grades the open answers at
    once (T6), and without it they cannot be sent; `schedule` asks Windows for the
    reminder of the plan (R25), and without it nothing is asked; `explain` answers the
    requests to the assistant of the reader (T10), and without it none is answered;
    `local_models` lists the models that Ollama has, and without it the local model is
    taken as not running."""
    app = FastAPI(title="Bosh mow", version=__version__)
    app.state.folder = folder
    app.state.grade = grade
    app.state.schedule = schedule
    app.state.explain = explain
    app.state.local_models = local_models
    app.include_router(router)
    app.add_exception_handler(ValueError, _broken_rule)
    return app


def _broken_rule(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=400)


def _folder(request: Request) -> DataFolder:
    return request.app.state.folder


Folder = Annotated[DataFolder, Depends(_folder)]


def _database(folder: Folder) -> Iterator[sqlite3.Connection]:
    with closing(connect(folder.database)) as connection:
        yield connection


Database = Annotated[sqlite3.Connection, Depends(_database)]


@router.get("/health")
def health() -> dict[str, str]:
    """Tell the interface that the backend is running."""
    return {"status": "ok", "version": __version__}


# Settings, chosen at first launch (Bienvenue)


@router.get("/settings")
def read_settings(db: Database) -> Settings | None:
    """The settings, or null as long as the first launch is not completed."""
    return get_settings(db)


@router.put("/settings")
def write_settings(settings: Settings, db: Database, request: Request) -> Settings:
    """Save the settings; Windows is asked first when the reminder changes, and
    nothing is saved if it refuses."""
    check_settings(settings)
    before = get_settings(db)
    schedule = request.app.state.schedule
    if schedule is not None and to_schedule(before, settings):
        schedule(settings)
    save_settings(db, settings)
    if before is not None and before.translate != settings.translate:
        if settings.translate:
            translation.queue_missing(db)  # T9: what is not translated yet
        else:
            translation.stop_translations(db)  # what waits is dropped
    return settings


# Paramètres: the AIs as they are, without spending a call


@dataclass(frozen=True)
class AIState:
    local: str  # ready, missing (Ollama runs without the model) or off
    claude: ClaudeState
    waiting_for_claude: int  # the tasks not done yet, for Claude…
    translations_waiting: int  # … and for the local model (T9)


@router.get("/ai")
def read_ai(db: Database, folder: Folder, request: Request) -> AIState:
    """The local model as Ollama lists it, Claude as its last call in the log tells,
    and the tasks still to do."""
    models = request.app.state.local_models
    for_claude, for_local = waiting_tasks(db, {translation.TASK})
    return AIState(
        local_state(models() if models else None, LOCAL_MODEL),
        claude_state(folder.ai_log, status.claude_installed()),
        for_claude,
        for_local,
    )


# Paramètres, Données: the data folder and its backups


@dataclass(frozen=True)
class DataState:
    folder: str
    last_backup: datetime | None  # in local time


@router.get("/data")
def read_data(folder: Folder) -> DataState:
    """Where the data is, and when it was last copied."""
    return DataState(str(folder.root), last_backup(folder.backups))


@router.post("/data/backup")
def save_backup(folder: Folder) -> DataState:
    """Copy the database now (« Sauvegarder maintenant »)."""
    back_up(folder.database, folder.backups, datetime.now())
    return read_data(folder)


# The French of what Claude writes in English (T9)


@dataclass(frozen=True)
class TextsShown:
    texts: list[str]  # in English, as a screen shows them


@router.post("/french")
def read_french(shown: TextsShown, db: Database) -> dict[str, str]:
    """The French of the texts already translated by the local model, by their
    English; none while translation is off, so that the English shows."""
    settings = get_settings(db)
    if settings is not None and not settings.translate:
        return {}
    return french_of(db, shown.texts)


# Subjects (Mes matières, Matière)


@router.get("/subjects")
def subjects(db: Database) -> list[SubjectSummary]:
    """The active subjects, the closest exam first."""
    return list_subjects(db)


@router.get("/subjects/{subject_id}")
def subject(subject_id: int, db: Database) -> Subject:
    return _subject(db, subject_id)


@dataclass(frozen=True)
class ExamDate:
    exam_date: date


@router.put("/subjects/{subject_id}/exam-date")
def move_exam(subject_id: int, new: ExamDate, db: Database) -> Subject:
    """Move the exam date of a subject: its final exam and its mid-term follow (R20)."""
    change_exam_date(db, subject_id, new.exam_date)
    return _subject(db, subject_id)


# Creation of a subject (Nouvelle matière): a draft, its files, the proposal of
# Claude, then the validation by the student.


@dataclass(frozen=True)
class NewSubject:
    name: str
    exam_date: date


@router.post("/subjects", status_code=201)
def new_subject(new: NewSubject, db: Database) -> Subject:
    """Start a subject as a draft, which stays hidden until it is validated."""
    return _subject(db, create_draft_subject(db, new.name, new.exam_date))


@router.get("/draft")
def draft(db: Database) -> Subject | None:
    """The subject left being created, to take it up again; null if there is none."""
    return get_draft(db)


@router.put("/subjects/{subject_id}")
def change_draft(subject_id: int, new: NewSubject, db: Database) -> Subject:
    """Change the name or the exam date of a subject still being created."""
    _draft(db, subject_id)
    update_draft(db, subject_id, new.name, new.exam_date)
    return _subject(db, subject_id)


@router.post("/subjects/{subject_id}/files", status_code=201)
def add_file(
    subject_id: int, file: UploadFile, db: Database, folder: Folder
) -> Resource:
    """Import a PDF or Markdown file into a draft; 400 with the reason if it cannot."""
    _draft(db, subject_id)
    name = Path(file.filename or "").name  # never a path, only a name
    return import_file(db, folder.resources, subject_id, name, file.file.read())


@router.delete("/subjects/{subject_id}/files/{file_id}", status_code=204)
def delete_file(subject_id: int, file_id: int, db: Database, folder: Folder) -> None:
    for resource in _draft(db, subject_id).resources:
        if resource.id == file_id:
            remove_file(db, folder.resources, resource)
            return
    raise HTTPException(404, "Ce fichier n'existe pas.")


@router.post("/subjects/{subject_id}/proposal", status_code=202)
def ask_proposal(subject_id: int, db: Database) -> ProposalState:
    """Ask Claude for objectives and chapters (T1), in the background."""
    subject = _subject(db, subject_id)
    if not subject.resources:
        raise HTTPException(400, "Importe au moins un fichier.")
    if subject.chapters:
        raise HTTPException(409, "Cette matière a déjà ses chapitres.")
    request_proposal(db, subject_id)
    state = proposal_state(db, subject_id)
    assert state is not None  # a proposal was just asked for
    return state


@router.get("/subjects/{subject_id}/proposal")
def proposal(subject_id: int, db: Database) -> ProposalState | None:
    """Where the proposal stands, or null if none was asked for. The interface asks
    again until it is done or failed."""
    _subject(db, subject_id)
    return proposal_state(db, subject_id)


@router.post("/subjects/{subject_id}/validate")
def validate(subject_id: int, proposal: Proposal, db: Database) -> Subject:
    """Save the objectives and chapters as corrected by the student (R2, R3).

    Without Claude, the chapters can be empty: the objectives are then written by
    hand, and the proposal is validated later in the same way. Once the chapters are
    known, the pages mostly in images are described in the background (T11), then
    chapter 1 is prepared: its notions and questions (T1 pass 2, T2).
    """
    _subject(db, subject_id)
    activate_subject(
        db, subject_id, proposal.objectives, proposal.chapters, proposal.glossary
    )
    if proposal.chapters:
        request_descriptions(db, subject_id)
        # After the descriptions: the questions of a chapter need them (R38).
        request_preparation(db, chapter_ids(db, subject_id)[0])
    return _subject(db, subject_id)


@router.get("/subjects/{subject_id}/descriptions")
def descriptions(subject_id: int, db: Database) -> list[DescriptionCount]:
    """For each PDF file with pages mostly in images, how many are described (T11)."""
    _subject(db, subject_id)
    return description_counts(db, subject_id)


# Chapters: their notions and questions, prepared by Claude, then validated (R3)


@dataclass(frozen=True)
class QuestionSummary:
    id: int
    role: str
    format: str
    statement: str
    reported: bool
    written: bool  # by the student (T4), in their words
    due: bool  # in the daily queue now


@dataclass(frozen=True)
class ExerciseSummary:
    id: int
    kind: str  # worked, completion or solo (T3)
    format: str  # value or open: how its result is given
    statement: str
    reported: bool


@dataclass(frozen=True)
class NotionWithQuestions:
    id: int
    number: int
    title: str
    summary: str
    resource_id: int
    first_page: int
    last_page: int
    studied: bool
    questions: list[QuestionSummary]  # [] while Claude writes them
    writing: QuestionsState | None  # where their writing stands; null if never asked
    exercises: list[ExerciseSummary]  # [] while Claude writes them, or if none
    exercise_writing: ExercisesState | None  # null if never asked


@dataclass(frozen=True)
class ChapterView:
    id: int
    number: int
    title: str
    role: str
    notions: list[NotionWithQuestions]  # [] until they are validated


@dataclass(frozen=True)
class ChapterSummary:
    """A chapter in the list of its subject, with where its notions stand."""

    number: int
    title: str
    role: str
    notions: int  # validated
    studied: int  # R13
    preparation: str | None  # the proposal of its notions, until they are validated


@dataclass(frozen=True)
class NotionTitles:
    titles: list[str]  # one per notion proposed, in order


@router.get("/subjects/{subject_id}/chapters")
def chapters(subject_id: int, db: Database) -> list[ChapterSummary]:
    _subject(db, subject_id)
    summaries = []
    for chapter_id in chapter_ids(db, subject_id):
        number, title, role = db.execute(
            "SELECT number, title, role FROM chapter WHERE id = ?", (chapter_id,)
        ).fetchone()
        notions = get_notions(db, chapter_id)
        state = None if notions else preparation_state(db, chapter_id)
        summaries.append(
            ChapterSummary(
                number,
                title,
                role,
                len(notions),
                sum(notion.studied for notion in notions),
                state.status if state else None,
            )
        )
    return summaries


@router.get("/subjects/{subject_id}/chapters/{number}")
def chapter(subject_id: int, number: int, db: Database) -> ChapterView:
    return _chapter_view(db, _chapter_id(db, subject_id, number))


@router.get("/subjects/{subject_id}/chapters/{number}/preparation")
def preparation(subject_id: int, number: int, db: Database) -> PreparationState | None:
    """Where the preparation of a chapter stands; null if it was never asked for."""
    return preparation_state(db, _chapter_id(db, subject_id, number))


@router.post("/subjects/{subject_id}/chapters/{number}/preparation", status_code=202)
def prepare_chapter(subject_id: int, number: int, db: Database) -> PreparationState:
    """Préparer ce chapitre: ask Claude for its notions (T1 pass 2)."""
    chapter_id = _chapter_id(db, subject_id, number)
    if get_notions(db, chapter_id):
        raise HTTPException(409, "Les notions de ce chapitre sont déjà validées.")
    request_preparation(db, chapter_id)
    state = preparation_state(db, chapter_id)
    assert state is not None  # it was just asked for
    return state


@router.post("/subjects/{subject_id}/chapters/{number}/notions")
def validate_chapter(
    subject_id: int, number: int, notions: NotionTitles, db: Database
) -> ChapterView:
    """Save the notions proposed for a chapter, with the titles the student gave them
    (R3); Claude then writes the questions of each one (T2)."""
    chapter_id = _chapter_id(db, subject_id, number)
    validate_notions(db, chapter_id, notions.titles)
    return _chapter_view(db, chapter_id)


@router.post("/notions/{notion_id}/questions", status_code=202)
def write_questions(notion_id: int, db: Database) -> QuestionsState:
    """Ask Claude again for the questions of a notion, after a failure (T2)."""
    if get_questions(db, notion_id):
        raise HTTPException(409, "Cette notion a déjà ses questions.")
    request_questions(db, notion_id)
    state = questions_state(db, notion_id)
    assert state is not None  # it was just asked for
    return state


@router.post("/notions/{notion_id}/exercises", status_code=202)
def write_exercises(notion_id: int, db: Database) -> ExercisesState:
    """Ask Claude again for the exercises of a notion, after a failure (T3)."""
    if not get_questions(db, notion_id):
        raise HTTPException(409, "Les questions de cette notion ne sont pas écrites.")
    if get_exercises(db, notion_id):
        raise HTTPException(409, "Cette notion a déjà ses exercices.")
    request_exercises(db, notion_id)
    state = exercises_state(db, notion_id)
    assert state is not None  # it was just asked for
    return state


@router.post("/questions/{question_id}/report", status_code=204)
def report(question_id: int, db: Database) -> None:
    """Signaler: take a wrong question, or a wrong exercise, out of the reviews."""
    report_question(db, question_id)


# Evaluations (R19 to R24)


@router.get("/evaluations")
def evaluations(db: Database) -> list[Upcoming]:
    """The evaluations to come, by the day they are announced for; those whose day is
    two days away or closer are composed by Claude in the background (T7)."""
    catch_up(db, date.today(), datetime.now(UTC))
    return evaluations_to_come(db, date.today())


@router.get("/evaluations/past")
def evaluations_past(db: Database) -> list[Past]:
    """The evaluations handed in, the latest first, with their mark once graded
    (R23)."""
    catch_up(db, date.today(), datetime.now(UTC))
    return past_evaluations(db)


@router.get("/evaluations/{evaluation_id}")
def evaluation(evaluation_id: int, db: Database) -> Exam:
    """An evaluation before, during and after its taking (R21)."""
    return get_exam(db, evaluation_id, datetime.now(UTC))


@router.post("/evaluations/{evaluation_id}/start")
def start_evaluation(evaluation_id: int, db: Database) -> Exam:
    """Start an evaluation: its clock runs from now, even with the app closed (R21)."""
    start_exam(db, evaluation_id, date.today(), datetime.now(UTC))
    return get_exam(db, evaluation_id, datetime.now(UTC))


@dataclass(frozen=True)
class ExamAnswer:
    chosen_option: int | None = None  # an MCQ, from 1
    text: str | None = None  # the other formats; both null: no answer
    confidence: Confidence | None = None


@router.put("/evaluation-questions/{question_id}/answer", status_code=204)
def answer_in_exam(question_id: int, given: ExamAnswer, db: Database) -> None:
    """Save an answer of the copy as soon as it is given (R21)."""
    taking.give_answer(
        db,
        question_id,
        given.chosen_option,
        given.text,
        given.confidence,
        datetime.now(UTC),
    )


@router.post("/evaluations/{evaluation_id}/hand-in")
def hand_in_copy(evaluation_id: int, db: Database) -> Exam:
    """Hand in a copy: Claude grades it in the background (T8)."""
    hand_in(db, evaluation_id, datetime.now(UTC))
    return get_exam(db, evaluation_id, datetime.now(UTC))


@router.get("/evaluations/{evaluation_id}/result")
def evaluation_result(evaluation_id: int, db: Database) -> Report:
    """The result of a copy graded (R23); 409 while its grading is pending."""
    if get_exam(db, evaluation_id, datetime.now(UTC)).state != "graded":
        raise HTTPException(409, "La correction est en attente.")
    return get_report(db, evaluation_id, datetime.now(UTC))


@dataclass(frozen=True)
class Argument:
    text: str  # in the student's words


@router.post("/evaluation-questions/{question_id}/contest", status_code=202)
def contest_question(question_id: int, argument: Argument, db: Database) -> ContestView:
    """Contester: Claude re-examines the question in the background (R22, T8)."""
    contest(db, question_id, argument.text, datetime.now(UTC))
    view = contest_of(db, question_id)
    assert view is not None  # it was just made
    return view


# Studying: the day, the daily queue and a new notion (R6 to R18, R26, R27)


@dataclass(frozen=True)
class QueueStarted:
    id: int
    planned: int  # questions in the queue at its start


@dataclass(frozen=True)
class AnswerGiven:
    """An MCQ is answered with the number of its option, a value or a short answer with
    its text; neither is "Je ne sais pas"."""

    question_id: int
    chosen_option: int | None
    confidence: Confidence | None
    seconds: int
    answer_text: str | None = None


@dataclass(frozen=True)
class OpenAnswerWritten:
    question_id: int
    answer_text: str
    seconds: int | None = None  # an exercise: given as it is sent, without confidence


@dataclass(frozen=True)
class GradingStarted:
    id: int


@dataclass(frozen=True)
class ConfidenceGiven:
    confidence: Confidence
    seconds: int


@dataclass(frozen=True)
class ClaimStarted:
    id: int


@dataclass(frozen=True)
class SessionEnd:
    completed: bool  # the queue emptied or its time up; the notion studied to the end


@dataclass(frozen=True)
class DayStatus:
    minimum_done: bool  # the day is successful (R26)


@dataclass(frozen=True)
class ThoughtNoted:
    text: str


@dataclass(frozen=True)
class ThoughtDecision:
    planned_for: str | None  # local date and time "YYYY-MM-DDTHH:MM"; null: dropped


@dataclass(frozen=True)
class Wandering:
    question_id: int | None  # the question shown


@router.get("/today")
def day(db: Database) -> Today:
    """Where the day stands, for the home screen."""
    return today(db, date.today(), datetime.now(UTC))


@router.post("/sessions", status_code=201)
def new_queue(db: Database) -> QueueStarted:
    """Start the daily queue, the minimum session (R12)."""
    session_id = start_queue(db, date.today(), datetime.now(UTC))
    (planned,) = db.execute(
        "SELECT planned FROM study_session WHERE id = ?", (session_id,)
    ).fetchone()
    return QueueStarted(session_id, planned)


@router.get("/sessions/{session_id}/next")
def next_in_queue(session_id: int, db: Database) -> QuestionToAsk | None:
    """The next question of the daily queue; null once it is empty."""
    return next_question(db, session_id, datetime.now(UTC))


@router.post("/sessions/{session_id}/answers")
def give_answer(session_id: int, given: AnswerGiven, db: Database) -> Correction:
    """Grade an answer at once, without AI (T5); set the next date of its question."""
    return answer(
        db,
        session_id,
        given.question_id,
        given.chosen_option,
        given.confidence,
        given.seconds,
        datetime.now(UTC),
        given.answer_text,
    )


@router.post("/answers")
def give_free_answer(given: AnswerGiven, db: Database) -> Correction:
    """An answer out of any session, at the end of a notion in free reading (R37):
    graded at once without AI (T5), it sets the next date of its question."""
    return answer(
        db,
        None,
        given.question_id,
        given.chosen_option,
        given.confidence,
        given.seconds,
        datetime.now(UTC),
        given.answer_text,
    )


@router.get("/resources/{resource_id}/notion-ends")
def ends_of_notions(resource_id: int, db: Database) -> list[NotionEnd]:
    """The notions studied in a file, each with the questions at its end (R37)."""
    _resource(db, resource_id)
    return notion_ends(db, resource_id, date.today())


@router.get("/notions/{notion_id}/end-questions")
def questions_at_the_end(notion_id: int, db: Database) -> list[QuestionToAsk]:
    """2 or 3 closed questions of a notion studied, to test oneself (R37)."""
    try:
        return end_questions(db, notion_id, date.today())
    except LookupError as missing:
        raise HTTPException(404, "Cette notion n'existe pas.") from missing


@dataclass(frozen=True)
class QuestionOnPassage:
    """A question written on a passage of the reader (T4)."""

    statement: str
    page: int
    passage: str


@dataclass(frozen=True)
class QuestionOnChapter:
    """A question written from the Chapitre page (T4)."""

    statement: str


@router.post("/resources/{resource_id}/user-questions", status_code=201)
def write_on_passage(
    resource_id: int, written: QuestionOnPassage, db: Database
) -> UserQuestion:
    """A question written on a passage: Claude completes it in the background (T4)."""
    _resource(db, resource_id)
    passage = Passage(resource_id, written.page, written.passage)
    return _user_question(db, from_passage(db, passage, written.statement))


@router.post("/subjects/{subject_id}/chapters/{number}/user-questions", status_code=201)
def write_on_chapter(
    subject_id: int, number: int, written: QuestionOnChapter, db: Database
) -> UserQuestion:
    """A question written from the Chapitre page: Claude completes it in the
    background and finds its notion (T4)."""
    chapter_id = _chapter_id(db, subject_id, number)
    return _user_question(db, from_chapter(db, chapter_id, written.statement))


@router.get("/subjects/{subject_id}/chapters/{number}/user-questions")
def questions_written(subject_id: int, number: int, db: Database) -> list[UserQuestion]:
    """The questions the student wrote on a chapter, the last one first."""
    return chapter_questions(db, _chapter_id(db, subject_id, number))


@router.get("/user-questions/{user_question_id}")
def question_written(user_question_id: int, db: Database) -> UserQuestion:
    """Where a question written by the student stands: the interface asks until
    Claude has completed it."""
    return _user_question(db, user_question_id)


@router.post("/user-questions/{user_question_id}/add")
def add_written_question(
    user_question_id: int, reviewed: Reviewed, db: Database
) -> UserQuestion:
    """Add a question written by the student to the reviews, once reviewed (T4)."""
    _user_question(db, user_question_id)
    add_to_reviews(db, user_question_id, reviewed, datetime.now(UTC))
    return _user_question(db, user_question_id)


@router.post("/user-questions/{user_question_id}/retry", status_code=204)
def complete_again(user_question_id: int, db: Database) -> None:
    """Ask Claude again for a question that waits for it, or whose completion failed."""
    _user_question(db, user_question_id)
    retry_completion(db, user_question_id)


@router.delete("/user-questions/{user_question_id}", status_code=204)
def drop_written_question(user_question_id: int, db: Database) -> None:
    """Drop a question written by the student, until it is added to the reviews."""
    _user_question(db, user_question_id)
    remove_user_question(db, user_question_id)


# The assistant of the reader (T10, R30-R35)


@dataclass(frozen=True)
class AssistantOpened:
    """Where the assistant is opened in the reader: on a passage selected, to explain,
    or on the document read, with no passage (R33)."""

    page: int  # of the passage, or the page read
    passage: str | None = None


@dataclass(frozen=True)
class Requested:
    """A request to the assistant: a quick action, or the student's own question."""

    action: str  # explain, why, example, step_by_step, code, develop or free
    question: str | None = None  # for free
    page: int | None = None  # the page read, on the document


@dataclass(frozen=True)
class ExchangeStarted:
    id: int


@dataclass(frozen=True)
class VerificationAnswered:
    answer_text: str


@router.post("/resources/{resource_id}/conversations", status_code=201)
def open_assistant(
    resource_id: int, opened: AssistantOpened, db: Database
) -> Conversation:
    """Open the assistant on a passage (R30), tied to the notion of its page (R35),
    or on the document read (R33)."""
    _resource(db, resource_id)
    if opened.passage is None:
        return _conversation(db, open_on_document(db, resource_id, opened.page))
    passage = Passage(resource_id, opened.page, opened.passage)
    return _conversation(db, open_conversation(db, passage))


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: int, db: Database) -> Conversation:
    """A conversation and where its exchanges stand: the interface asks until the
    assistant has answered."""
    return _conversation(db, conversation_id)


@router.post("/conversations/{conversation_id}/exchanges", status_code=202)
def ask_the_assistant(
    conversation_id: int,
    requested: Requested,
    db: Database,
    folder: Folder,
    request: Request,
) -> ExchangeStarted:
    """Ask the assistant, which answers at once, Claude or the local model (T10)."""
    explain: Explainer | None = request.app.state.explain
    if explain is None:
        raise HTTPException(503, "L'assistant n'est pas disponible.")
    _conversation(db, conversation_id)
    exchange_id = ask_assistant(
        db, conversation_id, requested.action, requested.question, requested.page
    )
    answer_in_background(folder.database, exchange_id, explain)
    return ExchangeStarted(exchange_id)


@router.post("/exchanges/{exchange_id}/verification", status_code=202)
def answer_the_verification(
    exchange_id: int,
    answered: VerificationAnswered,
    db: Database,
    folder: Folder,
    request: Request,
) -> None:
    """Answer the question of verification of an exchange (R32): it is graded at once,
    like an open answer (T6)."""
    grade: Grader | None = request.app.state.grade
    if grade is None:
        raise HTTPException(503, "La correction par Claude n'est pas disponible.")
    try:
        answer_verification(db, exchange_id, answered.answer_text)
    except LookupError as error:
        raise HTTPException(404, "Cet échange n'existe pas.") from error
    grade_verification_in_background(folder.database, exchange_id, grade)


@router.post("/exchanges/{exchange_id}/add", status_code=201)
def add_exchange_to_queue(exchange_id: int, db: Database) -> UserQuestion:
    """« Ajouter à ma file »: the question of verification, to review in « Créées par
    toi » before it enters the reviews (R35)."""
    try:
        user_question_id = add_to_queue(db, exchange_id)
    except LookupError as error:
        raise HTTPException(404, "Cet échange n'existe pas.") from error
    return _user_question(db, user_question_id)


def _conversation(db: sqlite3.Connection, conversation_id: int) -> Conversation:
    found = get_conversation(db, conversation_id)
    if found is None:
        raise HTTPException(404, "Cette conversation n'existe pas.")
    return found


@router.post("/sessions/{session_id}/gradings", status_code=202)
def send_open_answer(
    session_id: int,
    written: OpenAnswerWritten,
    db: Database,
    folder: Folder,
    request: Request,
) -> GradingStarted:
    """Send an open answer to Claude at once (T6), while the confidence is chosen."""
    grade: Grader | None = request.app.state.grade
    if grade is None:
        raise HTTPException(503, "La correction par Claude n'est pas disponible.")
    grading_id = start_grading(
        db, session_id, written.question_id, written.answer_text, written.seconds
    )
    grade_in_background(folder.database, grading_id, grade)
    return GradingStarted(grading_id)


@router.post("/gradings/{grading_id}/confidence")
def confide(grading_id: int, given: ConfidenceGiven, db: Database) -> GradingState:
    """The confidence in an open answer already sent (R6): the answer enters the
    history once its grading is done too."""
    _grading(db, grading_id)
    return give_confidence(db, grading_id, given.confidence, given.seconds)


@router.get("/gradings/{grading_id}")
def grading(grading_id: int, db: Database) -> GradingState:
    """Where the grading of an open answer stands: the interface asks until it is
    done."""
    return _grading(db, grading_id)


def _grading(db: sqlite3.Connection, grading_id: int) -> GradingState:
    state = grading_state(db, grading_id)
    if state is None:
        raise HTTPException(404, "Cette correction n'existe pas.")
    return state


@router.post("/answers/{answer_id}/claim", status_code=202)
def claim(answer_id: int, db: Database) -> ClaimStarted:
    """Je pense avoir juste (T5): Claude judges the answer again, in the background."""
    return ClaimStarted(make_claim(db, answer_id))


@router.get("/claims/{claim_id}")
def claim_of(claim_id: int, db: Database) -> ClaimState:
    """Where a claim stands: the interface asks until Claude has decided."""
    state = claim_state(db, claim_id)
    if state is None:
        raise HTTPException(404, "Cette demande n'existe pas.")
    return state


@router.post("/sessions/{session_id}/end")
def end_study(session_id: int, ending: SessionEnd, db: Database) -> DayStatus:
    """End a session once its thoughts are sorted (R17)."""
    return DayStatus(finish(db, session_id, ending.completed, date.today()))


@router.post("/sessions/{session_id}/thoughts", status_code=201)
def note_thought(session_id: int, thought: ThoughtNoted, db: Database) -> Thought:
    """Put a thought aside without leaving the question (key P, R17)."""
    return Thought(add_thought(db, session_id, thought.text), thought.text.strip())


@router.get("/sessions/{session_id}/thoughts")
def thoughts(session_id: int, db: Database) -> list[Thought]:
    """The thoughts still to plan or drop before the session ends (R17)."""
    return undecided_thoughts(db, session_id)


@router.post("/thoughts/{thought_id}/decision", status_code=204)
def decide(thought_id: int, decision: ThoughtDecision, db: Database) -> None:
    when = (
        datetime.fromisoformat(decision.planned_for) if decision.planned_for else None
    )
    decide_thought(db, thought_id, when)


@router.post("/sessions/{session_id}/wanderings", status_code=204)
def wandered(session_id: int, wandering: Wandering, db: Database) -> None:
    """J'ai décroché: counted, and the session goes on (R18)."""
    add_wandering(db, session_id, wandering.question_id)


@router.get("/notions/next")
def notion_to_study(db: Database) -> NotionToStudy | None:
    """The next notion to study, in the subject furthest behind its final exam."""
    return next_notion(db, date.today())


@router.get("/notions/{notion_id}")
def notion(notion_id: int, db: Database) -> NotionToStudy:
    return _notion(db, notion_id)


@router.get("/notions/{notion_id}/pages")
def notion_pages(notion_id: int, db: Database) -> list[PageText]:
    """The pages of a notion, for its guided reading (R13)."""
    found = _notion(db, notion_id)
    return get_pages(db, found.resource_id, found.first_page, found.last_page)


@router.post("/notions/{notion_id}/session", status_code=201)
def study_notion(notion_id: int, db: Database) -> NotionSession:
    """Start the study of a notion: pretests, reading, then test (R13)."""
    return start_notion(db, notion_id, date.today())


# The planning, computed on each request from what is left to study (R36)


@router.get("/planning")
def planning(
    db: Database, first: date | None = None, last: date | None = None
) -> list[EveningView]:
    """The evenings of this week, from Monday to Sunday, or of some days."""
    today = date.today()
    first = first or today - timedelta(days=today.weekday())
    last = last or first + timedelta(days=6)
    return evenings_between(db, first, last, today)


# Statistics, computed from the history on each request (R28, R29)


@router.get("/stats")
def stats(db: Database, period: Period = "four_weeks") -> Statistics:
    """The Statistiques page: over 4 weeks, or since the first day of study."""
    return statistics(db, period, date.today())


@router.get("/stats/days")
def days_of_study(db: Database) -> list[StudyDay]:
    """Every day with study time or done (R26): regularity and study time charts."""
    return study_days(db)


@router.get("/subjects/{subject_id}/figures")
def key_figures(subject_id: int, db: Database) -> SubjectFigures:
    """The key figures of a subject (S9)."""
    if not subject_exists(db, subject_id):
        raise HTTPException(404, "Cette matière n'existe pas.")
    return subject_figures(db, subject_id)


@router.get("/sessions/report")
def report_of_sessions(
    db: Database, ids: Annotated[list[int], Query(min_length=1)]
) -> SessionReport:
    """The report of a sitting: its daily queue and the notions studied after it."""
    return session_report(db, ids, date.today())


# The reader: the imported files, untouched, and their outline (R4)


@dataclass(frozen=True)
class ResourceView:
    """An imported file with its subject: the reader offers its other files."""

    id: int
    subject_id: int
    file_name: str
    kind: str
    page_count: int  # pages of a PDF, sections of a Markdown file
    last_page: int | None  # where free reading left it (R37)


@router.get("/resources/{resource_id}")
def resource(resource_id: int, db: Database) -> ResourceView:
    return _resource(db, resource_id)


@router.get("/resources/{resource_id}/pages")
def resource_pages(resource_id: int, db: Database) -> list[PageText]:
    """Every page of a file as text: the reader shows a Markdown file so."""
    found = _resource(db, resource_id)
    return get_pages(db, resource_id, 1, found.page_count)


@router.get("/resources/{resource_id}/file")
def resource_file(resource_id: int, db: Database, folder: Folder) -> FileResponse:
    row = db.execute(
        "SELECT kind FROM resource WHERE id = ?", (resource_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Ce fichier n'existe pas.")
    (kind,) = row
    path = copy_path(folder.resources, resource_id, kind)
    if not path.exists():
        raise HTTPException(404, "La copie de ce fichier est introuvable.")
    media = "application/pdf" if kind == "pdf" else "text/markdown; charset=utf-8"
    return FileResponse(path, media_type=media)


@router.get("/resources/{resource_id}/outline")
def resource_outline(resource_id: int, db: Database) -> list[Heading]:
    """The outline of a file, for the table of contents of the reader."""
    if (
        db.execute("SELECT 1 FROM resource WHERE id = ?", (resource_id,)).fetchone()
        is None
    ):
        raise HTTPException(404, "Ce fichier n'existe pas.")
    return get_document(db, resource_id).headings


# Free reading (R37): highlights, the page where a file was left, the time spent


@dataclass(frozen=True)
class NewHighlight:
    page: int
    start: int  # in characters of the text of the page, as the reader shows it
    stop: int
    text: str


@router.get("/resources/{resource_id}/highlights")
def highlights_of(resource_id: int, db: Database) -> list[Highlight]:
    _resource(db, resource_id)
    return get_highlights(db, resource_id)


@router.post("/resources/{resource_id}/highlights")
def highlight(resource_id: int, new: NewHighlight, db: Database) -> Highlight:
    _resource(db, resource_id)
    return add_highlight(db, resource_id, new.page, new.start, new.stop, new.text)


@router.delete("/highlights/{highlight_id}", status_code=204)
def unhighlight(highlight_id: int, db: Database) -> None:
    remove_highlight(db, highlight_id)


@dataclass(frozen=True)
class Position:
    page: int


@router.put("/resources/{resource_id}/position", status_code=204)
def reading_position(resource_id: int, position: Position, db: Database) -> None:
    """Note the page being read: free reading opens the file there again (R37)."""
    _resource(db, resource_id)
    save_position(db, resource_id, position.page, datetime.now(UTC))


@dataclass(frozen=True)
class NewReading:
    resource_id: int


@dataclass(frozen=True)
class ReadingStarted:
    id: int


@router.post("/readings")
def begin_reading(new: NewReading, db: Database) -> ReadingStarted:
    """A free reading starts: its time counts in the statistics, never for the day."""
    _resource(db, new.resource_id)
    return ReadingStarted(
        start_reading(db, new.resource_id, date.today(), datetime.now(UTC))
    )


@dataclass(frozen=True)
class ReadingTime:
    seconds: int  # of actual reading since it started


@router.put("/readings/{reading_id}", status_code=204)
def reading_time(reading_id: int, time: ReadingTime, db: Database) -> None:
    try:
        count_reading(db, reading_id, time.seconds, datetime.now(UTC))
    except LookupError as missing:
        raise HTTPException(404, str(missing)) from None


def _user_question(db: sqlite3.Connection, user_question_id: int) -> UserQuestion:
    question = get_user_question(db, user_question_id)
    if question is None:
        raise HTTPException(404, "Cette question n'existe pas.")
    return question


def _chapter_id(db: sqlite3.Connection, subject_id: int, number: int) -> int:
    row = db.execute(
        "SELECT id FROM chapter WHERE subject_id = ? AND number = ?",
        (subject_id, number),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Ce chapitre n'existe pas.")
    return row[0]


def _chapter_view(db: sqlite3.Connection, chapter_id: int) -> ChapterView:
    number, title, role = db.execute(
        "SELECT number, title, role FROM chapter WHERE id = ?", (chapter_id,)
    ).fetchone()
    due = {q.question_id for q in due_questions(db, datetime.now(UTC))}
    notions = [
        NotionWithQuestions(
            notion.id,
            notion.number,
            notion.title,
            notion.summary,
            notion.resource_id,
            notion.first_page,
            notion.last_page,
            notion.studied,
            [
                QuestionSummary(
                    q.id,
                    q.role,
                    q.format,
                    q.statement,
                    q.reported,
                    q.written,
                    q.id in due,
                )
                for q in get_questions(db, notion.id)
            ],
            questions_state(db, notion.id),
            [
                ExerciseSummary(
                    e.id, e.exercise or "", e.format, e.statement, e.reported
                )
                for e in get_exercises(db, notion.id)
            ],
            exercises_state(db, notion.id),
        )
        for notion in get_notions(db, chapter_id)
    ]
    return ChapterView(chapter_id, number, title, role, notions)


def _resource(db: sqlite3.Connection, resource_id: int) -> ResourceView:
    row = db.execute(
        "SELECT id, subject_id, file_name, kind,"
        " (SELECT COUNT(*) FROM page p WHERE p.resource_id = r.id), last_page"
        " FROM resource r WHERE id = ?",
        (resource_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Ce fichier n'existe pas.")
    return ResourceView(*row)


def _notion(db: sqlite3.Connection, notion_id: int) -> NotionToStudy:
    found = find_notion(db, notion_id)
    if found is None:
        raise HTTPException(404, "Cette notion n'existe pas.")
    return found


def _subject(db: sqlite3.Connection, subject_id: int) -> Subject:
    subject = get_subject(db, subject_id)
    if subject is None:
        raise HTTPException(404, "Cette matière n'existe pas.")
    return subject


def _draft(db: sqlite3.Connection, subject_id: int) -> Subject:
    """A subject being created: its files can still change."""
    subject = _subject(db, subject_id)
    if subject.status != "draft":
        raise HTTPException(409, "Cette matière est déjà créée.")
    return subject
